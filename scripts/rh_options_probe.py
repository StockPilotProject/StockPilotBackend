"""
Robinhood agentic Trading MCP -- options schema/data probe (read-only, no orders).

Purpose: capture two things we don't know yet, needed to build correct wrapper
code for the live options-insights feature:
  1. The REAL token-response shape from a code exchange -- specifically
     whether it includes a `refresh_token` (and `expires_in`), so we know how
     to mint fresh access tokens later without re-doing OAuth every time.
  2. The REAL argument/response schemas for the options-chain tools
     (get_option_chains, get_option_instruments, get_option_quotes, and any
     other "*option*" tool) -- `tools/list` self-documents argument names via
     JSON Schema, and one live read chain shows us the actual response field
     names (strike, expiration, open_interest, volume, ...).

This performs NO writes and NO orders -- tools/list plus a handful of
tools/call reads only. Token values are redacted in the saved output; only
field names/metadata are recorded. Output: /tmp/rh_options_probe_output.json

Usage:
    python3 scripts/rh_options_probe.py [TICKER]   # TICKER defaults to SPY

Flow (one process, so the in-memory PKCE state survives):
  1. Prints an authorization URL. Open it in a browser and approve.
  2. Robinhood redirects to the registered callback URL (the page may fail to
     load -- that's fine). Copy the FULL redirected URL from the address bar.
  3. Paste it back here. The script exchanges the code, dumps schemas, and
     makes a best-effort get_option_chains -> get_option_instruments ->
     get_option_quotes chain for TICKER.
  4. If any guessed call fails (wrong argument name), the JSON-RPC error is
     printed along with that tool's real inputSchema, and you drop into a
     small REPL to retry manually in the SAME authenticated session --
     no need to re-run OAuth.
"""
import sys
import json
import datetime
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, ".")

import httpx

from app.brokers import robinhood

OUTPUT_PATH = "/tmp/rh_options_probe_output.json"


def redact(obj):
    if isinstance(obj, dict):
        return {k: ("<redacted>" if "token" in k.lower() else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v) for v in obj]
    return obj


def third_friday(year: int, month: int) -> str:
    d = datetime.date(year, month, 1)
    fridays = 0
    while True:
        if d.weekday() == 4:  # Friday
            fridays += 1
            if fridays == 3:
                return d.isoformat()
        d += datetime.timedelta(days=1)


def nearest_third_friday() -> str:
    today = datetime.date.today()
    candidate = third_friday(today.year, today.month)
    if candidate < today.isoformat():
        y, m = (today.year, today.month + 1) if today.month < 12 else (today.year + 1, 1)
        candidate = third_friday(y, m)
    return candidate


def save(log: dict) -> None:
    with open(OUTPUT_PATH, "w") as f:
        json.dump(log, f, indent=2, default=str)


def init_session(access_token: str) -> str | None:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    resp = httpx.post(robinhood.MCP_URL, headers=headers, timeout=30, json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "StockPilot-options-probe", "version": "0.1.0"},
        },
    })
    resp.raise_for_status()
    return resp.headers.get("Mcp-Session-Id")


def call(access_token: str, session_id: str | None, name: str, arguments: dict) -> dict:
    """One tools/call, parsed. Returns the raw JSON-RPC response (result or error)."""
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id
    resp = httpx.post(robinhood.MCP_URL, headers=headers, timeout=30, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    })
    parsed = robinhood._parse_mcp_response(resp)
    if "error" in parsed:
        return {"ok": False, "error": parsed["error"]}
    data = robinhood._result_json(parsed.get("result", {}))
    return {"ok": True, "data": data}


def find_ids(obj, seen=None) -> list[str]:
    """Best-effort: hunt for plausible instrument-id-like strings anywhere in a result."""
    seen = seen if seen is not None else []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("id", "instrument_id") and isinstance(v, str):
                seen.append(v)
            else:
                find_ids(v, seen)
    elif isinstance(obj, list):
        for v in obj:
            find_ids(v, seen)
    return seen


def main() -> None:
    ticker = sys.argv[1].upper() if len(sys.argv) > 1 else "SPY"
    expiration = nearest_third_friday()
    log: dict = {"ticker": ticker, "target_expiration": expiration, "attempts": []}

    url, txn_id = robinhood.build_authorization_url(user_id="probe")
    print("\n1) Open this URL in your browser and approve:\n")
    print("   " + url + "\n")
    print("2) After approving you'll be redirected (the page may fail to load --")
    print("   that's OK). Copy the FULL redirected URL from the address bar.\n")
    redirected = input("3) Paste the full redirected URL here:\n   ").strip()

    q = parse_qs(urlparse(redirected).query)
    code = (q.get("code") or [""])[0]
    state = (q.get("state") or [""])[0]
    if not code or not state:
        print("\n!! Could not find code/state in that URL. Aborting.")
        sys.exit(1)

    pending = robinhood.consume_state(state, txn_id)
    if not pending:
        print("\n!! State not recognized (expired or mismatched). Re-run the script.")
        sys.exit(1)

    # Raw token POST (not robinhood.exchange_code) so we see the FULL response shape.
    client_id = robinhood._get_client_id()
    resp = httpx.post(robinhood.TOKEN_ENDPOINT, data={
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": robinhood.REDIRECT_URI,
        "client_id": client_id,
        "code_verifier": pending["code_verifier"],
    }, timeout=20)
    resp.raise_for_status()
    token_json = resp.json()
    access_token = token_json["access_token"]
    log["token_response_shape"] = redact(token_json)
    print(f"\n=== Token response fields: {list(token_json.keys())} ===")
    save(log)

    session_id = init_session(access_token)

    tools = robinhood.list_tools(access_token)
    log["tools"] = tools
    option_tools = [t for t in tools if "option" in t.get("name", "").lower()]
    print(f"\n=== {len(option_tools)} option-related tool(s) (full list saved to {OUTPUT_PATH}) ===")
    for t in option_tools:
        print(f"  • {t['name']}")
        print(f"    schema: {json.dumps(t.get('inputSchema', {}))}")
    save(log)

    def try_call(name: str, args: dict) -> dict:
        result = call(access_token, session_id, name, args)
        log["attempts"].append({"tool": name, "args": args, "result": result})
        save(log)
        print(f"\n--- {name}({args}) ---")
        print(json.dumps(result, indent=2, default=str)[:3000])
        return result

    print(f"\n=== Best-effort chain for {ticker}, target expiration {expiration} ===")
    chains = try_call("get_option_chains", {"underlying_symbol": ticker})

    instruments = try_call("get_option_instruments", {
        "chain_symbol": ticker, "expiration_dates": expiration,
    })

    ids = find_ids(instruments.get("data")) if instruments.get("ok") else []
    if ids:
        try_call("get_option_quotes", {"instrument_ids": ids[:5]})
    else:
        print("\n(no instrument ids found automatically -- use the REPL below "
              "once you see the real get_option_instruments response shape)")

    print("\n=== Manual REPL (same authenticated session, no re-auth needed) ===")
    print("Enter a tool name and JSON args to retry any failed step. Type 'done' to finish.\n")
    while True:
        name = input("tool name (or 'done'): ").strip()
        if not name or name.lower() == "done":
            break
        args_raw = input("JSON args, e.g. {\"symbol\": \"SPY\"}: ").strip()
        try:
            args = json.loads(args_raw) if args_raw else {}
        except json.JSONDecodeError as e:
            print(f"  !! invalid JSON: {e}")
            continue
        try_call(name, args)

    print(f"\nDone. Full log (token values redacted) saved to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
