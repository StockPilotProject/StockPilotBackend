"""
Robinhood agentic Trading MCP — tool-surface probe.

Purpose: verify what tools the live MCP actually exposes to our OAuth client —
specifically whether any OPTIONS-order tools are available yet. As of 2026-06 the
beta is equities-only (review_equity_order / place_equity_order / cancel_equity_order);
options are listed as "rolling out" but not yet exposed to agents. Betas roll out
per-account, so this confirms against YOUR authenticated session, not the docs.

This does NOT place any order. It only lists tools. The access token is held in
memory for the length of the run and never stored or logged (same policy as the
app's holdings sync).

Usage:
    python3 scripts/rh_probe.py

Flow (one process, so the in-memory PKCE state survives):
  1. Prints an authorization URL. Open it in a browser and approve.
  2. Robinhood redirects to the registered callback URL. If the frontend isn't
     running the browser will show a connection error — that's fine; copy the
     FULL redirected URL from the address bar (it contains ?code=...&state=...).
  3. Paste it back here. The script exchanges the code and dumps tools/list.
"""
import sys
import json
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, ".")

from app.brokers import robinhood

# Keywords that would indicate options / order-execution capability.
OPTION_HINTS = ("option", "call", "put", "chain", "greeks")
ORDER_HINTS = ("order", "place", "buy", "sell", "trade", "review", "cancel")


def main() -> None:
    url, txn_id = robinhood.build_authorization_url(user_id="probe")
    print("\n1) Open this URL in your browser and approve:\n")
    print("   " + url + "\n")
    print("2) After approving you'll be redirected (the page may fail to load —")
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

    token = robinhood.exchange_code(code, pending["code_verifier"])["access_token"]
    tools = robinhood.list_tools(token)
    # token drops out of scope here — never persisted, never logged.

    print(f"\n=== Robinhood MCP exposed {len(tools)} tool(s) ===\n")
    names = []
    for t in tools:
        name = t.get("name", "?")
        names.append(name)
        desc = (t.get("description") or "").splitlines()[0][:100]
        print(f"  • {name:28s} {desc}")

    lower = [n.lower() for n in names]
    has_options = [n for n in names if any(k in n.lower() for k in OPTION_HINTS)]
    has_orders = [n for n in names if any(k in n.lower() for k in ORDER_HINTS)]

    print("\n=== VERDICT ===")
    print(f"  Order/execution tools present : {has_orders or 'NONE'}")
    print(f"  Options-specific tools present: {has_options or 'NONE — options not exposed to this account yet'}")
    if not has_options:
        print("\n  → Options auto-execution is blocked at Robinhood's end for this")
        print("    account. Re-run this probe periodically; when option tools appear,")
        print("    the execution layer can be built against their real schemas.")

    # Full schemas for reference (strikes/expiry/etc. shape matters for later).
    print("\n=== RAW tools/list (schemas) ===")
    print(json.dumps(tools, indent=2)[:6000])


if __name__ == "__main__":
    main()
