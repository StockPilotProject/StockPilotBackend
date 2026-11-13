import logging
from fastapi import APIRouter, Depends, HTTPException, Cookie, Response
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

# Name of the HttpOnly cookie that binds the OAuth transaction to the browser
# that started the flow. See app/brokers/robinhood.py:build_authorization_url.
_RH_TXN_COOKIE = "rh_oauth_txn"
# Secure cookies require HTTPS; disable in local dev where the backend is on http.
_COOKIES_SECURE = os.getenv("COOKIES_SECURE", "true").lower() != "false"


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

    Sets a HttpOnly/Secure/SameSite=Lax cookie carrying a high-entropy
    transaction id that binds the eventual OAuth callback to THIS browser.
    The callback refuses to consume the pending `state` unless the browser
    presents a matching cookie, which prevents an attacker who learned a
    `state` value from having a victim's authorization `code` written under
    the attacker's user_id.

    In dev (ROBINHOOD_MOCK=true) this short-circuits OAuth: it syncs seeded
    holdings directly and returns them, so no redirect is needed.
    """
    if ROBINHOOD_MOCK:
        holdings = robinhood_mock.fetch_holdings_mock()
        rows = store.write_broker_snapshot(user_id, "robinhood", holdings)
        logger.info("Robinhood MOCK | %d holding(s) synced", len(rows))
        return {"mock": True, "holdings": rows}

    try:
        url, txn_id = robinhood.build_authorization_url(user_id)
    except Exception as e:
        logger.error("Robinhood connect failed: %s", e)
        raise HTTPException(status_code=502, detail=f"Robinhood connect failed: {e}")

    # Bind the OAuth transaction to the browser that started it. HttpOnly so
    # JS cannot read the cookie; SameSite=Lax so it is sent on the top-level
    # redirect back from Robinhood but not on cross-site subresource requests;
    # path scoped to the callback so it is never attached to any other route;
    # max_age matches the server-side _PENDING_TTL.
    response.set_cookie(
        key=_RH_TXN_COOKIE,
        value=txn_id,
        max_age=600,
        httponly=True,
        secure=_COOKIES_SECURE,
        samesite="lax",
        path="/api/broker/robinhood/callback",
    )
    return {"authorization_url": url}


@router.get("/broker/robinhood/callback")
def robinhood_callback(
    code: str = "",
    state: str = "",
    error: str = "",
    rh_oauth_txn: str | None = Cookie(default=None),
):
    """
    OAuth redirect target. The acting StockPilot identity is NOT taken from
    the query string -- it is proven by the `rh_oauth_txn` HttpOnly cookie
    the backend set on the browser when the flow started. The cookie value
    must match the server-side pending entry for the given `state`, or the
    exchange is refused. The ephemeral access token is used in memory only
    and discarded; the refresh token is Fernet-encrypted before storage.
    """
    # Always clear the single-use transaction cookie, even on error paths.
    def _redirect(target: str) -> RedirectResponse:
        resp = RedirectResponse(target)
        resp.delete_cookie(_RH_TXN_COOKIE, path="/api/broker/robinhood/callback")
        return resp

    if error:
        return _redirect(f"{FRONTEND_URL}/chat?broker=error")

    if not code or not state or not rh_oauth_txn:
        logger.warning("Robinhood callback rejected: missing code/state/cookie")
        return _redirect(f"{FRONTEND_URL}/chat?broker=error")

    pending = robinhood.consume_state(state, rh_oauth_txn)
    if not pending:
        # consume_state logs the specific reason (missing/mismatched cookie,
        # unknown state, or expired entry). All collapse to the same user-
        # visible error so an attacker cannot distinguish them.
        return _redirect(f"{FRONTEND_URL}/chat?broker=error")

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
        return _redirect(f"{FRONTEND_URL}/chat?broker=error")

    return _redirect(f"{FRONTEND_URL}/chat?broker=connected")
