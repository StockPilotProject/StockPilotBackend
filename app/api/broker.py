import logging
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

import os
from app.auth import get_current_user_id
from app import store, broker_crypto, config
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
    store.delete_broker(user_id, req.broker)
    store.delete_broker_credential(user_id, req.broker)
    logger.info("Broker disconnect | user=%s broker=%s", user_id, req.broker)
    return {"broker": req.broker, "disconnected": True}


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
        #
        # Gate: the only consumer of this credential is the account-gated
        # options board (app/tools/options_board.py), which is structurally
        # limited to `TRADES_ENABLED_USER_ID` via `config.is_trades_user`.
        # For every other user the holdings sync MUST stay ephemeral — this
        # matches the "Nothing is stored" consent the user accepted
        # (RobinhoodConsentModal.jsx) and DESIGN.md / trades-execution-design.md
        # §5 ("Holdings sync stays ephemeral — this reversal applies only to
        # the trades execution path"). The refresh token is simply dropped
        # (goes out of scope with `token`) for non-gated users.
        refresh_token = token.get("refresh_token")
        if refresh_token and config.is_trades_user(pending["user_id"]):
            store.save_broker_credential(
                pending["user_id"], "robinhood",
                broker_crypto.encrypt(refresh_token),
                token.get("scope"),
            )
            logger.info(
                "Robinhood credential persisted (trades-enabled user) | user=%s",
                pending["user_id"],
            )
        elif refresh_token:
            logger.info(
                "Robinhood refresh token discarded per no-storage consent | user=%s",
                pending["user_id"],
            )
    except Exception as e:
        logger.error("Robinhood callback failed: %s", e)
        return RedirectResponse(f"{FRONTEND_URL}/chat?broker=error")

    return RedirectResponse(f"{FRONTEND_URL}/chat?broker=connected")
