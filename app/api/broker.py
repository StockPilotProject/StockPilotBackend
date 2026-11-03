import logging
from fastapi import APIRouter, Depends, HTTPException, Request, Response, Cookie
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
# Cookies are sent over HTTPS in prod. The frontend-to-backend handshake can
# run on plain http://localhost during development, so make the Secure flag
# configurable rather than hardcoded.
_COOKIE_SECURE = os.getenv("OAUTH_COOKIE_SECURE", "true").lower() != "false"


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
def robinhood_connect(response: Response, user_id: str = Depends(get_current_user_id)):
    """
    Begin the Robinhood OAuth flow. Returns an authorization URL the frontend
    redirects the user to. Also used for 'refresh' (re-auth each time).

    In dev (ROBINHOOD_MOCK=true) this short-circuits OAuth: it syncs seeded
    holdings directly and returns them, so no redirect is needed.

    Sets an HttpOnly, SameSite=Lax binding cookie on the initiating browser.
    The callback requires the cookie to match the pending entry before using
    the state-owner's user_id, which prevents an attacker from minting an
    authorization URL bound to their own user_id and tricking a victim's
    browser into completing it (CWE-290).
    """
    if ROBINHOOD_MOCK:
        holdings = robinhood_mock.fetch_holdings_mock()
        rows = store.write_broker_snapshot(user_id, "robinhood", holdings)
        logger.info("Robinhood MOCK | %d holding(s) synced", len(rows))
        return {"mock": True, "holdings": rows}

    try:
        url, binding_secret = robinhood.build_authorization_url(user_id, with_binding=True)
    except Exception as e:
        logger.error("Robinhood connect failed: %s", e)
        raise HTTPException(status_code=502, detail=f"Robinhood connect failed: {e}")

    response.set_cookie(
        key=robinhood.BINDING_COOKIE_NAME,
        value=binding_secret,
        max_age=robinhood._PENDING_TTL,
        httponly=True,
        secure=_COOKIE_SECURE,
        samesite="lax",
        path="/api/broker/robinhood",
    )
    return {"authorization_url": url}


@router.get("/broker/robinhood/callback")
def robinhood_callback(
    response: Response,
    code: str = "",
    state: str = "",
    error: str = "",
    rh_oauth_bind: str | None = Cookie(default=None),
):
    """
    OAuth redirect target (browser, no auth header — identity carried by `state`
    AND by the HttpOnly `rh_oauth_bind` cookie set when the flow started).
    Exchanges the code, fetches holdings via MCP, stores the snapshot, and DISCARDS
    the token. Then redirects the user back to the app.

    Rejects the callback if the browser does not present the binding cookie
    that was set on `/broker/robinhood/connect` — this blocks the attacker who
    hands a victim an authorization URL whose state is bound to the attacker's
    user_id, because the victim's browser does not carry that cookie.
    """
    # Always clear the binding cookie on the way out: it's single-use.
    def _clear_and_redirect(target: str) -> RedirectResponse:
        r = RedirectResponse(target)
        r.delete_cookie(robinhood.BINDING_COOKIE_NAME, path="/api/broker/robinhood")
        return r

    if error:
        return _clear_and_redirect(f"{FRONTEND_URL}/chat?broker=error")

    if not state or not code:
        return _clear_and_redirect(f"{FRONTEND_URL}/chat?broker=error")

    pending = robinhood.consume_state(state, binding_secret=rh_oauth_bind)
    if not pending:
        logger.warning(
            "Robinhood callback rejected: state/binding mismatch (cookie_present=%s)",
            bool(rh_oauth_bind),
        )
        return _clear_and_redirect(f"{FRONTEND_URL}/chat?broker=error")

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
        return _clear_and_redirect(f"{FRONTEND_URL}/chat?broker=error")

    return _clear_and_redirect(f"{FRONTEND_URL}/chat?broker=connected")
