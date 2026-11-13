import logging
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

import os
from app.auth import get_current_user_id
from app import store, broker_crypto
from app.portfolio.sources import get_broker_source, available_brokers
from app.brokers import robinhood, robinhood_mock

logger = logging.getLogger(__name__)
router = APIRouter()

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")
ROBINHOOD_MOCK = os.getenv("ROBINHOOD_MOCK", "false").lower() == "true"


class ConnectRequest(BaseModel):
    broker: str


def _sync_holdings(user_id: str, broker: str) -> list[dict]:
    """Pull holdings from a synchronous broker source and write the snapshot."""
    source = get_broker_source(broker)
    holdings = store.write_broker_snapshot(user_id, broker, source.get_holdings())
    logger.info("Broker sync | user=%s broker=%s holdings=%d", user_id, broker, len(holdings))
    return holdings


@router.get("/broker/available")
def list_available():
    return {"brokers": available_brokers()}


@router.get("/broker/status")
def status(user_id: str = Depends(get_current_user_id)):
    return {"accounts": store.get_connected_accounts(user_id)}


@router.post("/broker/connect")
def connect(req: ConnectRequest, user_id: str = Depends(get_current_user_id)):
    """Connect a synchronous broker source (e.g. mock). Robinhood uses its own OAuth flow."""
    try:
        holdings = _sync_holdings(user_id, req.broker)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"broker": req.broker, "holdings": holdings}


@router.post("/broker/sync")
def sync(req: ConnectRequest, user_id: str = Depends(get_current_user_id)):
    try:
        holdings = _sync_holdings(user_id, req.broker)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"broker": req.broker, "holdings": holdings}


@router.post("/broker/disconnect")
def disconnect(req: ConnectRequest, user_id: str = Depends(get_current_user_id)):
    # Upstream revocation first (best-effort) so the Robinhood-side grant is
    # invalidated before we drop the only pointer we have to it. If this fails
    # we still proceed with the local delete -- the app-side kill switch is
    # authoritative per docs/trades-execution-design.md §6b -- but we report
    # the revoke outcome back to the caller so the UI can distinguish
    # "disconnected AND revoked at broker" from "local only".
    revoked = False
    if req.broker == "robinhood":
        cred = store.get_broker_credential(user_id, req.broker)
        if cred:
            try:
                refresh_token = broker_crypto.decrypt(cred["encrypted_refresh_token"])
                revoked = robinhood.revoke_refresh_token(refresh_token)
            except Exception as e:
                # Decrypt failures and anything else must not block the local
                # delete -- logged and swallowed, revoked stays False.
                logger.warning(
                    "Broker disconnect | upstream revoke failed user=%s broker=%s err=%s",
                    user_id, req.broker, e,
                )
    store.delete_broker(user_id, req.broker)
    store.delete_broker_credential(user_id, req.broker)
    logger.info(
        "Broker disconnect | user=%s broker=%s upstream_revoked=%s",
        user_id, req.broker, revoked,
    )
    return {"broker": req.broker, "disconnected": True, "upstream_revoked": revoked}


# ---------------- Robinhood OAuth flow (ephemeral token) ----------------
@router.post("/broker/robinhood/connect")
def robinhood_connect(user_id: str = Depends(get_current_user_id)):
    """
    Begin the Robinhood OAuth flow. Returns an authorization URL the frontend
    redirects the user to. Also used for 'refresh' (re-auth each time).

    In dev (ROBINHOOD_MOCK=true) this short-circuits OAuth: it syncs seeded
    holdings directly and returns them, so no redirect is needed.
    """
    if ROBINHOOD_MOCK:
        holdings = robinhood_mock.fetch_holdings_mock()
        rows = store.write_broker_snapshot(user_id, "robinhood", holdings)
        logger.info("Robinhood MOCK | %d holding(s) synced", len(rows))
        return {"mock": True, "holdings": rows}

    try:
        url = robinhood.build_authorization_url(user_id)
    except Exception as e:
        logger.error("Robinhood connect failed: %s", e)
        raise HTTPException(status_code=502, detail=f"Robinhood connect failed: {e}")
    return {"authorization_url": url}


@router.get("/broker/robinhood/callback")
def robinhood_callback(code: str = "", state: str = "", error: str = ""):
    """
    OAuth redirect target (browser, no auth header — identity carried by `state`).
    Exchanges the code, fetches holdings via MCP, stores the snapshot, and DISCARDS
    the token. Then redirects the user back to the app.
    """
    if error:
        return RedirectResponse(f"{FRONTEND_URL}/chat?broker=error")

    pending = robinhood.consume_state(state)
    if not pending or not code:
        return RedirectResponse(f"{FRONTEND_URL}/chat?broker=error")

    try:
        token = robinhood.exchange_code(code, pending["code_verifier"])
        holdings = robinhood.fetch_holdings(token["access_token"])  # access token in memory only
        store.write_broker_snapshot(pending["user_id"], "robinhood", holdings)

        # Options-insights feature only (see docs/trades-execution-design.md
        # §5): persist the refresh token, encrypted, so options data can be
        # queried later without re-doing this OAuth dance every chat turn.
        # The access token above is still never persisted.
        refresh_token = token.get("refresh_token")
        if refresh_token:
            store.save_broker_credential(
                pending["user_id"], "robinhood",
                broker_crypto.encrypt(refresh_token),
                token.get("scope"),
            )
    except Exception as e:
        logger.error("Robinhood callback failed: %s", e)
        return RedirectResponse(f"{FRONTEND_URL}/chat?broker=error")

    return RedirectResponse(f"{FRONTEND_URL}/chat?broker=connected")
