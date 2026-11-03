"""
Robinhood Agentic Trading MCP integration — OAuth client + MCP wiring.

Ephemeral-token model (see DESIGN.md): the OAuth access token lives in memory only
for the duration of a holdings fetch. It is NEVER written to the database and NEVER
logged. We persist only the holdings snapshot.

Flow:
  connect  -> register client (DCR) + build PKCE authorization URL -> redirect user
  callback -> exchange code for token (in memory) -> fetch holdings via MCP
           -> store snapshot -> discard token

Discovered metadata (https://agent.robinhood.com/.well-known/oauth-authorization-server/mcp/trading):
  authorization_endpoint = https://robinhood.com/oauth
  token_endpoint         = https://api.robinhood.com/oauth2/token/
  registration_endpoint  = https://agent.robinhood.com/oauth/trading/register
  grant_types            = authorization_code, refresh_token
  PKCE S256 required; public client (token_endpoint_auth_method = none); scope = internal
"""
import os
import time
import json
import base64
import hashlib
import secrets
import logging

import httpx

from app.models.portfolio import Holding

logger = logging.getLogger(__name__)

MCP_URL = "https://agent.robinhood.com/mcp/trading"
AUTHORIZATION_ENDPOINT = "https://robinhood.com/oauth"
TOKEN_ENDPOINT = "https://api.robinhood.com/oauth2/token/"
REGISTRATION_ENDPOINT = "https://agent.robinhood.com/oauth/trading/register"
SCOPE = "internal"

REDIRECT_URI = os.getenv(
    "ROBINHOOD_REDIRECT_URI", "http://localhost:5173/api/broker/robinhood/callback"
)

# --- In-memory state (dev). Production: move client_id to config and pending
# state to a short-lived table so it survives restarts / multiple processes.
# Each pending entry additionally stores `binding_hash`: the SHA256 of a
# random secret set as an HttpOnly SameSite=Lax cookie on the browser that
# started the flow. The callback MUST present the matching secret, which
# cross-site navigations (phishing redirects to robinhood.com and back) do
# NOT carry, so an attacker-initiated authorization URL will fail even if a
# victim completes the consent. ---
_client_id: str | None = None
_pending: dict[str, dict] = {}  # state -> {user_id, code_verifier, binding_hash, created}
_PENDING_TTL = 600  # seconds

# Name of the cookie that carries the per-flow binding secret.
BINDING_COOKIE_NAME = "rh_oauth_bind"


# ---------------- PKCE ----------------
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _make_pkce() -> tuple[str, str]:
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
    return verifier, challenge


# ---------------- Dynamic Client Registration ----------------
def _get_client_id() -> str:
    global _client_id
    if _client_id:
        return _client_id
    body = {
        "client_name": "StockPilot",
        "redirect_uris": [REDIRECT_URI],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        "scope": SCOPE,
    }
    resp = httpx.post(REGISTRATION_ENDPOINT, json=body, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    _client_id = data["client_id"]
    logger.info("Robinhood DCR complete | client_id=%s", _client_id)
    return _client_id


def _purge_expired() -> None:
    now = time.time()
    for state in [s for s, v in _pending.items() if now - v["created"] > _PENDING_TTL]:
        _pending.pop(state, None)


def _hash_binding(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


# ---------------- Authorization URL ----------------
def build_authorization_url(user_id: str, *, with_binding: bool = False):
    """
    Build a Robinhood PKCE authorization URL.

    By default returns the URL string (preserved for dev probe scripts that
    drive the flow interactively from a terminal). When `with_binding=True`
    (used by the HTTP endpoint) returns `(url, binding_secret)` and stores
    the SHA256 of the secret alongside the pending entry so that the
    callback can verify the browser that started the flow is the one that
    is completing it.
    """
    _purge_expired()
    client_id = _get_client_id()
    verifier, challenge = _make_pkce()
    state = secrets.token_urlsafe(24)

    binding_secret: str | None = None
    binding_hash: str | None = None
    if with_binding:
        binding_secret = secrets.token_urlsafe(32)
        binding_hash = _hash_binding(binding_secret)

    _pending[state] = {
        "user_id": user_id,
        "code_verifier": verifier,
        "binding_hash": binding_hash,
        "created": time.time(),
    }

    from urllib.parse import urlencode
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPE,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    url = f"{AUTHORIZATION_ENDPOINT}?{urlencode(params)}"
    if with_binding:
        return url, binding_secret
    return url


def consume_state(state: str, binding_secret: str | None = None) -> dict | None:
    """
    Pop and return the pending entry for a state (one-time use).

    If the stored entry recorded a `binding_hash` (i.e. the flow was started
    via the authenticated HTTP endpoint, which also set an HttpOnly cookie
    on the initiator's browser), the caller MUST supply the matching
    `binding_secret` from that cookie. On any mismatch (missing cookie,
    wrong value, or no pending entry at all) the entry is discarded and
    None is returned, so an attacker-initiated authorization URL completed
    by a third-party victim's browser cannot be used to link that victim's
    brokerage credential to the attacker's account.
    """
    _purge_expired()
    entry = _pending.pop(state, None)
    if entry is None:
        return None
    expected = entry.get("binding_hash")
    if expected is not None:
        if not binding_secret:
            return None
        provided = _hash_binding(binding_secret)
        if not secrets.compare_digest(expected, provided):
            return None
    return entry


# ---------------- Token exchange ----------------
def exchange_code(code: str, code_verifier: str) -> dict:
    """
    Exchange an authorization code for tokens. Returns the full response
    (access_token, refresh_token, expires_in, scope, ...) -- callers decide
    what to keep. The access token is used in memory only; only a caller that
    explicitly opts into the encrypted-storage path (app/broker_crypto.py)
    persists the refresh_token.
    """
    client_id = _get_client_id()
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT_URI,
        "client_id": client_id,
        "code_verifier": code_verifier,
    }
    resp = httpx.post(TOKEN_ENDPOINT, data=data, timeout=20)
    resp.raise_for_status()
    return resp.json()


def refresh_access_token(refresh_token: str) -> dict:
    """
    Mint a fresh access token from a stored (decrypted) refresh token. Returns
    the full response -- if Robinhood rotates refresh tokens, the caller MUST
    persist the new `refresh_token` from this response (the old one may no
    longer be valid for a subsequent refresh).
    """
    client_id = _get_client_id()
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
    }
    resp = httpx.post(TOKEN_ENDPOINT, data=data, timeout=20)
    resp.raise_for_status()
    return resp.json()


# ---------------- Minimal MCP client (Streamable HTTP / JSON-RPC) ----------------
def _parse_mcp_response(resp: httpx.Response) -> dict:
    """MCP streamable HTTP may return JSON or SSE. Extract the JSON-RPC payload."""
    ctype = resp.headers.get("content-type", "")
    if "text/event-stream" in ctype:
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
        return {}
    return resp.json()


def _mcp(access_token: str) -> "list[Holding]":
    """
    Connect to the Robinhood Trading MCP, list tools, and call the positions tool.

    Phase B (live): confirm the exact positions tool name + argument/return shape
    via tools/list against a real authenticated session, then finalize parsing.
    """
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    rpc_id = 0

    def call(method: str, params: dict | None = None, session_id: str | None = None):
        nonlocal rpc_id
        rpc_id += 1
        h = dict(headers)
        if session_id:
            h["Mcp-Session-Id"] = session_id
        payload = {"jsonrpc": "2.0", "id": rpc_id, "method": method}
        if params is not None:
            payload["params"] = params
        return httpx.post(MCP_URL, json=payload, headers=h, timeout=30)

    # 1. initialize handshake
    init = call("initialize", {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "StockPilot", "version": "0.1.0"},
    })
    init.raise_for_status()
    session_id = init.headers.get("Mcp-Session-Id")

    # 2. List accounts (positions require an account_number argument).
    accounts_resp = call("tools/call", {"name": "get_accounts", "arguments": {}}, session_id)
    account_numbers = _extract_account_numbers(_parse_mcp_response(accounts_resp).get("result", {}))
    logger.info("RH MCP | %d account(s) found", len(account_numbers))

    # 3. Fetch positions per account and aggregate.
    holdings: list[Holding] = []
    for acct in account_numbers:
        pos_resp = call(
            "tools/call",
            {"name": "get_equity_positions", "arguments": {"account_number": acct}},
            session_id,
        )
        holdings.extend(_normalize_holdings(_parse_mcp_response(pos_resp).get("result", {})))

    merged = _merge_holdings(holdings)
    logger.info("RH MCP | %d holding(s) synced", len(merged))
    return merged


def _extract_account_numbers(result: dict) -> list[str]:
    data = _result_json(result)
    accounts = (data or {}).get("accounts", []) if isinstance(data, dict) else []
    return [a["account_number"] for a in accounts if not a.get("deactivated")]


def _result_json(result: dict):
    """MCP tool results wrap JSON in content[0].text or structuredContent."""
    if isinstance(result.get("structuredContent"), (dict, list)):
        sc = result["structuredContent"]
        return sc.get("data", sc) if isinstance(sc, dict) else sc
    content = result.get("content") or []
    if content and isinstance(content, list):
        try:
            parsed = json.loads(content[0].get("text", ""))
            return parsed.get("data", parsed) if isinstance(parsed, dict) else parsed
        except Exception:
            return None
    return None


def _merge_holdings(holdings: list) -> list:
    """Sum shares for the same ticker across accounts (keep first avg_cost)."""
    merged: dict[str, Holding] = {}
    for h in holdings:
        if h.ticker in merged:
            merged[h.ticker].shares += h.shares
        else:
            merged[h.ticker] = h
    return list(merged.values())


def _normalize_holdings(mcp_result: dict) -> "list[Holding]":
    """Convert an MCP get_equity_positions result into our Holding shape."""
    data = _result_json(mcp_result)

    positions = []
    if isinstance(data, dict):
        positions = data.get("positions") or data.get("results") or data.get("equity_positions") or []
    elif isinstance(data, list):
        positions = data

    holdings: list[Holding] = []
    for p in positions:
        if not isinstance(p, dict):
            continue
        ticker = p.get("symbol") or p.get("ticker") or p.get("instrument_symbol")
        shares = p.get("quantity") or p.get("shares")
        avg = p.get("average_buy_price") or p.get("avg_cost") or p.get("average_price")
        if ticker and shares is not None and float(shares) > 0:
            holdings.append(
                Holding(ticker=str(ticker).upper(), shares=float(shares),
                        avg_cost=float(avg) if avg is not None else None)
            )
    return holdings


def fetch_holdings(access_token: str) -> "list[Holding]":
    """Fetch holdings via the MCP. Token used in memory only, never persisted."""
    return _mcp(access_token)


def list_tools(access_token: str) -> list[dict]:
    """
    Diagnostic: initialize an MCP session and return the raw tools/list result.

    Used to verify what the Robinhood agentic Trading MCP actually exposes to our
    OAuth client — specifically whether any options-order tools are present yet
    (as of 2026-06 the beta is equities-only; options are "rolling out"). Betas
    roll out per-account, so this confirms against a real authenticated session
    rather than trusting the public docs. Token is used in memory only.
    """
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    init = httpx.post(MCP_URL, headers=headers, timeout=30, json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "StockPilot-probe", "version": "0.1.0"},
        },
    })
    init.raise_for_status()
    session_id = init.headers.get("Mcp-Session-Id")

    h = dict(headers)
    if session_id:
        h["Mcp-Session-Id"] = session_id
    resp = httpx.post(MCP_URL, headers=h, timeout=30, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/list",
    })
    resp.raise_for_status()
    result = _parse_mcp_response(resp).get("result", {})
    return result.get("tools", []) if isinstance(result, dict) else []


# ---------------- Generic read-only tool call (options-insights feature) ----------------
class RobinhoodToolError(Exception):
    """A Robinhood MCP tool call returned a JSON-RPC error."""


def call_tool(access_token: str, name: str, arguments: dict) -> dict | list | None:
    """
    Call one Robinhood MCP tool by name and return its parsed result data.

    Does its own initialize handshake per call (no persistent session across
    calls) -- same no-session-reuse design as `_mcp()`/`list_tools()`. Read-
    only by construction: this module never wraps `place_*`/`review_*`/
    `cancel_*` tools, so nothing that calls this function can place an order.
    """
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    init = httpx.post(MCP_URL, headers=headers, timeout=30, json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "StockPilot", "version": "0.1.0"},
        },
    })
    init.raise_for_status()
    session_id = init.headers.get("Mcp-Session-Id")

    h = dict(headers)
    if session_id:
        h["Mcp-Session-Id"] = session_id
    resp = httpx.post(MCP_URL, headers=h, timeout=30, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    })
    resp.raise_for_status()
    parsed = _parse_mcp_response(resp)
    if "error" in parsed:
        raise RobinhoodToolError(f"{name}({arguments}): {parsed['error']}")
    return _result_json(parsed.get("result", {}))


def _cursor_from_next_url(next_url: str) -> str | None:
    from urllib.parse import urlparse, parse_qs
    q = parse_qs(urlparse(next_url).query)
    return (q.get("cursor") or [None])[0]


def get_option_chains(access_token: str, underlying_symbol: str) -> list[dict]:
    """Chain metadata for an underlying (id, expiration_dates, ...)."""
    data = call_tool(access_token, "get_option_chains", {"underlying_symbol": underlying_symbol})
    return (data or {}).get("chains", []) if isinstance(data, dict) else []


def get_option_instruments(access_token: str, chain_symbol: str, expiration_date: str, max_pages: int = 20) -> list[dict]:
    """
    All instruments (both calls and puts) for one underlying + expiration,
    following pagination (`next` URL -> cursor) until exhausted or
    `max_pages` is hit (safety cap -- a single expiration shouldn't need
    more than a handful of pages).
    """
    instruments: list[dict] = []
    cursor: str | None = None
    for _ in range(max_pages):
        args = {"chain_symbol": chain_symbol, "expiration_dates": expiration_date}
        if cursor:
            args["cursor"] = cursor
        data = call_tool(access_token, "get_option_instruments", args)
        if not isinstance(data, dict):
            break
        instruments.extend(data.get("instruments", []))
        next_url = data.get("next")
        if not next_url:
            break
        cursor = _cursor_from_next_url(next_url)
        if not cursor:
            break
    return instruments


def get_option_quotes(access_token: str, instrument_ids: list[str]) -> list[dict]:
    """
    Market data (incl. `open_interest`/`volume`) per instrument, batched at
    20 ids/call per the tool's documented limit.
    """
    results: list[dict] = []
    for i in range(0, len(instrument_ids), 20):
        batch = instrument_ids[i:i + 20]
        data = call_tool(access_token, "get_option_quotes", {"instrument_ids": batch})
        if isinstance(data, dict):
            results.extend(data.get("results", []))
    return results
