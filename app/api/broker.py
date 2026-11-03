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

# Browser-binding cookie set at /broker/robinhood/connect time and verified at
# /broker/robinhood/callback. SameSite=Lax lets Robinhood's top-level redirect
# back to our callback carry the cookie, but blocks third-party iframe/XHR
# contexts. HttpOnly keeps it out of JavaScript. Secure is enabled when the
# redirect URI is https:// (prod); over plain http://localhost we leave it off
# so dev still works.
ROBINHOOD_BINDING_COOKIE = "rh_oauth_binding"
ROBINHOOD_BINDING_COOKIE_MAX_AGE = 600  # must be <= robinhood._PENDING_TTL
_REDIRECT_IS_HTTPS = os.getenv(
    "ROBINHOOD_REDIRECT_URI", "http://localhost:5173/api/broker/robinhood/callback"
).lower().startswith("https://")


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

    Security: in addition to the random `state` + PKCE, we plant an HttpOnly
    SameSite=Lax browser-binding cookie here and record its hash alongside the
    pending entry. The callback refuses to release the pending entry unless
    the request carries that cookie, so an attacker who mints a `state`
    bound to their own user_id cannot have a victim's browser complete the
    flow and write the victim's holdings/refresh token under the attacker's
    account.
    """
    if ROBINHOOD_MOCK:
        holdings = robinhood_mock.fetch_holdings_mock()
        rows = store.write_broker_snapshot(user_id, "robinhood", holdings)
        logger.info("Robinhood MOCK | %d holding(s) synced", len(rows))
        return {"mock": True, "holdings": rows}

    try:
        url, binding = robinhood.build_authorization_url(user_id, bind_browser=True)
    except Exception as e:
        logger.error("Robinhood connect failed: %s", e)
        raise HTTPException(status_code=502, detail=f"Robinhood connect failed: {e}")

    response.set_cookie(
        key=ROBINHOOD_BINDING_COOKIE,
        value=binding,
        max_age=ROBINHOOD_BINDING_COOKIE_MAX_AGE,
        httponly=True,
        secure=_REDIRECT_IS_HTTPS,
        samesite="lax",
        path="/",
    )
    return {"authorization_url": url}


@router.get("/broker/robinhood/callback")
def robinhood_callback(
    code: str = "",
    state: str = "",
    error: str = "",
    rh_oauth_binding: str | None = Cookie(default=None),
):
    """
    OAuth redirect target (browser, no Authorization header).

    Identity is NOT taken from `state` alone. We require the browser-binding
    cookie set at /broker/robinhood/connect time; robinhood.consume_state
    verifies its SHA-256 against the hash stored with the pending entry and
    returns None if it is missing or does not match. On rejection we abort
    before calling exchange_code / write_broker_snapshot / save_broker_credential,
    so no broker rows are ever written under a user_id that does not own this
    browser session.
    """
    def _fail(response: RedirectResponse) -> RedirectResponse:
        response.delete_cookie(ROBINHOOD_BINDING_COOKIE, path="/")
        return response

    if error:
        return _fail(RedirectResponse(f"{FRONTEND_URL}/chat?broker=error"))

    pending = robinhood.consume_state(state, browser_binding=rh_oauth_binding)
    if not pending or not code:
        logger.warning(
            "Robinhood callback rejected | state_present=%s code_present=%s binding_present=%s",
            bool(state), bool(code), bool(rh_oauth_binding),
        )
        return _fail(RedirectResponse(f"{FRONTEND_URL}/chat?broker=error"))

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
        return _fail(RedirectResponse(f"{FRONTEND_URL}/chat?broker=error"))

    return _fail(RedirectResponse(f"{FRONTEND_URL}/chat?broker=connected"))
