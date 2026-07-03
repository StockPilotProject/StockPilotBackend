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
# state to a short-lived table so it survives restarts / multiple processes. ---
_client_id: str | None = None
_pending: dict[str, dict] = {}  # state -> {user_id, code_verifier, created}
_PENDING_TTL = 600  # seconds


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


# ---------------- Authorization URL ----------------
def build_authorization_url(user_id: str) -> str:
    _purge_expired()
    client_id = _get_client_id()
    verifier, challenge = _make_pkce()
    state = secrets.token_urlsafe(24)
    _pending[state] = {"user_id": user_id, "code_verifier": verifier, "created": time.time()}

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
    return f"{AUTHORIZATION_ENDPOINT}?{urlencode(params)}"


def consume_state(state: str) -> dict | None:
    """Pop and return the pending entry for a state (one-time use)."""
    _purge_expired()
    return _pending.pop(state, None)


# ---------------- Token exchange (token kept in memory only) ----------------
def exchange_code(code: str, code_verifier: str) -> str:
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
    token = resp.json()["access_token"]
    # NOTE: token intentionally NOT stored or logged.
    return token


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
