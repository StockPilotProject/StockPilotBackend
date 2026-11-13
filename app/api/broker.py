import logging
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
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

# Name of the HttpOnly cookie that binds a Robinhood OAuth flow to the browser
# that started it. Set on /broker/robinhood/connect, verified on the callback
# -- see robinhood.consume_state. SameSite=Lax so Robinhood's cross-site
# redirect back to us still carries the cookie (top-level GET is Lax-allowed);
# Secure outside local dev.
_RH_NONCE_COOKIE = "rh_oauth_nonce"
_RH_NONCE_TTL = 600  # match robinhood._PENDING_TTL
_RH_COOKIE_SECURE = os.getenv("FRONTEND_URL", "").startswith("https://")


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

    Security: sets an HttpOnly, SameSite=Lax cookie (``rh_oauth_nonce``) that
    binds this flow to *this* browser. The callback requires the same nonce,
    so an attacker who mints a state on their account and tricks a victim into
    completing the Robinhood consent cannot persist the victim's tokens under
    the attacker's user_id -- the victim's browser does not carry the
    attacker's cookie.
    """
    if ROBINHOOD_MOCK:
        holdings = robinhood_mock.fetch_holdings_mock()
        rows = store.write_broker_snapshot(user_id, "robinhood", holdings)
        logger.info("Robinhood MOCK | %d holding(s) synced", len(rows))
        return {"mock": True, "holdings": rows}

    try:
        url, nonce = robinhood.build_authorization_url(user_id)
    except Exception as e:
        logger.error("Robinhood connect failed: %s", e)
        raise HTTPException(status_code=502, detail=f"Robinhood connect failed: {e}")
    response.set_cookie(
        key=_RH_NONCE_COOKIE,
        value=nonce,
        max_age=_RH_NONCE_TTL,
        httponly=True,
        secure=_RH_COOKIE_SECURE,
        samesite="lax",
        path="/api/broker/robinhood",
    )
    return {"authorization_url": url}


@router.get("/broker/robinhood/callback")
def robinhood_callback(
    code: str = "",
    state: str = "",
    error: str = "",
    rh_oauth_nonce: str | None = Cookie(default=None),
):
    """
    OAuth redirect target (browser, no auth header).

    The owning identity is drawn from ``_pending[state]``, but the browser
    completing the flow must present the ``rh_oauth_nonce`` HttpOnly cookie
    minted at /broker/robinhood/connect; ``consume_state`` constant-time
    matches it against the nonce stored for this ``state`` and refuses the
    flow on any mismatch. This prevents the finding's cross-tenant bind:
    an attacker who initiates the flow on their own account cannot have a
    victim complete it, because the victim's browser never had the
    attacker's cookie.

    Exchanges the code, fetches holdings via MCP, stores the snapshot, and
    DISCARDS the access token. Then redirects the user back to the app.
    """
    # Always clear the nonce cookie on the way out -- it is one-time use.
    def _redirect(target: str) -> RedirectResponse:
        resp = RedirectResponse(target)
        resp.delete_cookie(_RH_NONCE_COOKIE, path="/api/broker/robinhood")
        return resp

    if error:
        return _redirect(f"{FRONTEND_URL}/chat?broker=error")

    pending = robinhood.consume_state(state, rh_oauth_nonce)
    if not pending or not code:
        # Covers: unknown/expired state, missing or mismatched browser nonce,
        # and the no-code case. We log at warning so a real attack attempt is
        # visible without leaking which specific check failed to the browser.
        logger.warning(
            "Robinhood callback rejected | state_present=%s code_present=%s nonce_present=%s",
            bool(state), bool(code), bool(rh_oauth_nonce),
        )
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
