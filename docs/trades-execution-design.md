# Trades & Options Execution — Design Doc

**Status:** Design. Milestone 1 (read-only proposal engine) is buildable now;
execution (this doc) is Milestone 2, gated on a credential security review.
**Scope:** Personal, single-account feature. Not a general product capability.
**Owner:** account-gated to the primary user only.
**Master doc:** see `trades-architecture.md` for the end-to-end diagram, the
Red/Blue/Green debate layer, the monitoring layer, and the milestones.
**Last updated:** 2026-07-09

---

## 1. Goal

Give *one account* (mine) an autonomous-with-confirmation options-trading path:
initiate a trade from **Chat**, StockPilot proposes an options structure, I
**confirm**, and StockPilot executes it against my personal **Robinhood agentic
account**. Every proposal and fill is recorded and shown on a new **Trades**
page in the dashboard nav (alongside Home / Chat / Analysts).

This deliberately steps outside the product's core "we evaluate, we don't
recommend" principle — that principle stays intact for all other users and all
other surfaces. This feature is a personal carve-out, gated so it is invisible
and inert for everyone else.

### Autonomy level (decided)
**Propose-and-confirm.** SP never places an order unattended. It builds the
order, sizes it, runs Robinhood's pre-trade review, and shows me the full
details; nothing hits the market until I tap Confirm. Fully-autonomous
execution is explicitly out of scope until there is a live track record.

---

## 2. Robinhood account model + what's executable

### The Agentic Account is a *separate, funded account*
Agentic trading does **not** operate on the main brokerage account. You open a
**dedicated Robinhood agentic account** and fund it independently; the agent can
trade **only** in that account and cannot see or touch main-account holdings.
This is RH's core safety design — a bad agent trade can only affect what was
deliberately moved into the agentic account. **Implication:** buying power (and
position sizing, §6) is capped by whatever is funded into the agentic account,
not the full portfolio. The existing read-only holdings sync targets the main
account; the trades feature targets the agentic account.

### Asset classes: options CONFIRMED live on this account (2026-07-09)
The probe (`rh_probe.py`) against the live authenticated agentic account returned
**45 tools including the full options stack** — the "wait for options" gate is
**CLEARED**. Confirmed tools:
- **Equities:** `review_equity_order` → `place_equity_order` → `cancel_equity_order`,
  `get_equity_quotes`, `get_equity_historicals`, `get_equity_positions`, etc.
- **Options:** `get_option_chains`, `get_option_instruments`, `get_option_quotes`
  (real-time), `get_option_historicals`, `review_option_order` →
  `place_option_order` → `cancel_option_order`, `get_option_orders`,
  `get_option_positions`. **Index options supported (SPX / NDX / RUT)** — relevant
  for Fed/index trades (SPX = cash-settled, European, §1256 tax treatment).
- **P&L / data:** `get_pnl_trade_history`, `get_realized_pnl`, `get_index_quotes`,
  `get_earnings_calendar`, scanners.
- Broker-side gate: order tools require an `agentic_allowed=true` account; the
  tool descriptions instruct "Always confirm with the user before calling"
  (aligns with propose-and-confirm).

**Implication:** the IV/vol-crush prerequisite (§8.1) can be sourced from
`get_option_quotes` + `get_option_historicals` — no external data vendor needed.

**Decision: build order is now unblocked.** Remaining gates are ours, not RH's:
IV analysis (§8.1), encrypted credential storage + security review (§5),
guardrails (§6). Capture the full `place_option_order` / `review_option_order`
input schemas via one more probe round before writing the execution adapter.

### Availability detection (built, read-only)
- `app/brokers/robinhood.py :: list_tools(access_token)` — initializes an MCP
  session and returns `tools/list`.
- `scripts/rh_probe.py` — walks the existing OAuth flow and dumps the live tool
  surface, flagging any options/order tools. **Places no orders.** Re-run
  periodically; when options tools appear, capture their real argument/return
  schemas (strike/expiry/contract shape) — those schemas are unknown until then
  and block the execution adapter.

---

## 3. What the research says the decision logic must respect

The candle/FOMC backtest that kicked this off produced findings that directly
constrain any options strategy built here. Do not ignore them:

1. **No reliable day-of directional edge from FOMC timing.** 85 meetings /
   10.5 years: decision-day S&P return −0.12%, not significant (p=0.52). A
   naive "there's a Fed meeting → buy a PUT/CALL" bet is trading on noise.
2. **Options P&L around scheduled events is dominated by implied volatility,
   not direction — vol crush.** IV is bid up before a known FOMC date and
   collapses the instant the 2pm statement drops. A long option can lose money
   *even when direction is right*. The candle research never measured this;
   **an IV / vol-crush analysis is a prerequisite** before any real options
   logic is trusted (see §8).
3. **The one significant signal: rate CUTS sell off on the day** (−1.59% avg,
   p=0.043) and bounce +0.97% the next day. But cuts are rare (11 in 10 yr) and
   require knowing the action in advance. Not a standalone strategy.
4. **Decision days run ~30% wider than normal** (1.44% vs 1.11% intraday range)
   regardless of direction — the tradeable event-property is *volatility*, which
   points at defined-risk vol structures, not naked directional bets.

Implication for the decision agent: condition on **action + regime + IV**, favor
**defined-risk structures** (spreads), and treat vol crush as a first-class
input — never a pure directional candle prediction.

---

## 4. Architecture

```
Chat message ("buy me a put on SPY into the Fed")
      │
      ▼
Router (new `trade` intent, gated to allowlisted user)
      │
      ▼
Trade-proposal agent ── uses market data, FOMC/event calendar,
      │                  IV context, regime → builds a structured
      │                  OrderProposal (contract, strike, expiry, qty,
      │                  est. cost, max loss, rationale). NOT executed.
      ▼
Proposal persisted (status=proposed) ──► shown in Chat + Trades page
      │
      ▼  (user taps Confirm)
POST /trades/execute {proposal_id}
      │
      ├─ mint short-lived access token from stored refresh token (§5)
      ├─ review_* order  (pre-trade warnings; abort on warning class)
      ├─ enforce guardrails (§6)
      ├─ place_* order
      └─ record fill (status=executed|failed) ──► Trades page
```

### Components
- **Account gate** — a config allowlist (`TRADES_ENABLED_USER_IDS`, or gate on
  verified email). Backend endpoints 403 for anyone not on it. Frontend reads a
  capability flag (e.g. `/me/capabilities → {trades: true}`) so the **Trades**
  nav item and chat trade-actions render only for me. No email hardcoded in the
  frontend bundle.
- **Trade-proposal agent** — new agent under `app/agents/`. Produces an
  `OrderProposal`, never executes. Runs the reasoning scaffold + Strategy Library
  in `docs/options-decision-framework.md` (IV regime → view → defined-risk
  structure → EV/max-loss → size → refuse-if-bad). Carries the §3 caveats.
- **Execution service** — new module (`app/trades/`?). Owns the token mint →
  review → guardrails → place → record sequence. The *only* code path that can
  place an order.
- **Trades store** — new Supabase table(s), scoped to `user_id` (§7).
- **Trades page (frontend, separate repo)** — new nav item + page listing
  proposals and fills with status; a Confirm/Cancel control on pending
  proposals. Account-gated by the capability flag.

---

## 5. Auth / token lifecycle (decided: encrypted refresh token)

> **Read-only slice BUILT (2026-07-23).** The encrypted-refresh-token storage
> described below is live, but scoped ONLY to the options-insights feature
> (TC-21 in `docs/research-test-log.md`: live OI/volume board, filtered >1000
> OI and >1000 volume, top 5 by volume-then-OI, nearest monthly 3rd-Friday
> expiration). **No order tools are wrapped or imported anywhere** —
> `place_option_order`/`review_option_order`/`cancel_option_order` are not
> referenced in code. The token/revoke machinery below is real; the
> execution adapter (§6b, place→record) is still not built — that gate
> (credential security review before *placing* real trades) is still open.
> New files: `app/broker_crypto.py` (Fernet encrypt/decrypt),
> `supabase/migrations/008_broker_credentials.sql`, `app/tools/options_board.py`,
> `app/models/options_board.py`; `app/brokers/robinhood.py` gained
> `refresh_access_token`, `call_tool` (generic, read-only), and
> `get_option_chains`/`get_option_instruments`/`get_option_quotes` wrappers.
> Account gate: `TRADES_ENABLED_USER_ID` env var + `app.config.is_trades_user`
> — the tool is only ever added to the LLM's tool list for that one user_id,
> so it's structurally absent (not just hidden) for everyone else.

**This reverses the existing ephemeral-token principle — for this feature
only.** Today the RH token lives in memory only during the OAuth holdings-sync
and is discarded (documented in DESIGN.md / CLAUDE.md). Chat-initiated execution
happens at an arbitrary later time, so there is no in-memory token at confirm
time. Options considered:

- Re-auth per trade — safest, keeps zero-storage, but a browser round-trip on
  every trade. **Rejected** for UX.
- Session-scoped token — middle ground. **Rejected** — still re-auths often.
- **Store an encrypted refresh token — CHOSEN.** SP keeps a long-lived RH
  session so Confirm executes immediately.

### Requirements for the chosen path
- **Encrypted at rest.** Refresh token stored in a `broker_credentials` table,
  encrypted app-side (AES-GCM / Fernet) with a key from Secret Manager / env —
  never stored in plaintext, never logged. The DB never holds a usable token.
- **Access tokens stay ephemeral.** Minted from the refresh token on demand at
  execution time, held in memory for the request, discarded after. Only the
  refresh token is at rest.
- **Revoke / kill switch.** A one-call endpoint + Trades-page control that
  deletes the stored credential and (best-effort) revokes it at Robinhood.
  Killing it disables execution instantly; proposals can still be generated.
- **Scope minimization.** Request the narrowest RH scope that permits
  review+place; nothing broader.
- **Holdings sync stays ephemeral** — this reversal applies only to the trades
  execution path, not the existing read-only sync.

> Security note: this introduces a credential-at-rest that can place real
> trades. It is the single largest new attack surface in the system and must be
> reviewed as such (encryption key custody, revoke path, audit logging) before
> any execution code ships.

---

## 6. Guardrails (all enforced server-side, before `place_*`)

- **Propose-and-confirm** — no order without an explicit confirm tied to a
  specific proposal_id (no blanket approval).
- **Pre-trade review required** — always call `review_*` first; abort on
  disqualifying warning classes.
- **Position sizing cap** — max notional / premium per trade.
- **Concurrent-risk cap** — max aggregate open defined-risk across positions.
- **Defined-risk only (options)** — spreads, not naked short options; cap max
  loss per structure.
- **Daily kill-switch** — auto-halt execution after a daily loss threshold.
- **Full audit log** — every proposal, review result, confirm, and fill
  recorded immutably (the Trades table is the ledger).

---

## 6b. Execution safety & security (P2 — M2 acceptance criteria)

These gate Milestone 2 (execution); none block the read-only Milestone 1. From the
2026-07-12 design review.

**Quote-staleness & order integrity** (review #4):
- **Proposal expiry** — each proposal carries quote timestamps + a TTL; an expired
  proposal cannot be confirmed.
- **Re-quote before submit** — on Confirm, re-fetch quotes / buying power /
  positions and re-run the gates; abort if prices, buying power, exposure, or broker
  warnings changed beyond tolerance.
- **Limit price + permitted slippage** — never market orders; submit a limit at
  mid ± allowed slippage; reject fills worse than the limit.
- **Idempotency** — a one-time confirmation **nonce / idempotency key** per proposal
  prevents double submission on retry.
- **Atomic state machine** — `proposed → confirming → submitted → broker_pending →
  filled | rejected | expired`; transitions durable and single-writer.
- **Multi-leg atomicity** — submit spreads as a single multi-leg order; define
  partial-fill handling (cancel remainder / no legging-in).

**Portfolio-level risk** (review #9) — per-trade max loss is necessary, not sufficient:
- Concentration caps: per-underlying, per-sector, net directional (delta).
- **Event clustering** — cap correlated positions expiring around the same catalyst.
- **Buying-power reservation** — reserve BP at proposal time; reconcile at fill.
- Scenario stress: portfolio P&L under ±Nσ underlying moves and IV shocks before
  approving a new position.

**Token & authorization security** (review #10) — beyond "encrypted at rest" (§5):
- **Key versioning + rotation**; decrypt supports old key versions mid-rotation.
- **Durable disabled flag checked server-side immediately before every submit** —
  the kill-switch is authoritative; broker-side "best-effort" revoke is *not* the
  sole safety mechanism.
- **Auth / CSRF** on Confirm and Revoke endpoints (state-changing, real money).
- Audit log: retention + redaction (never log tokens/PII); every proposal, re-quote,
  confirm, submit, fill, and revoke recorded immutably.

---

## 7. Data model (Supabase, scoped to user_id)

`broker_credentials`
- user_id, broker, encrypted_refresh_token, scope, created_at, revoked_at

`trade_proposals`
- id, user_id, source ("chat"), instrument_type ("equity"|"option"),
  symbol, side, quantity, option fields (contract_type, strike, expiry) — null
  until options land, est_cost, max_loss, rationale, status
  (proposed|confirmed|executed|failed|cancelled|expired), created_at

`trade_fills`
- id, proposal_id, user_id, rh_order_id, filled_qty, avg_price, status,
  review_warnings (jsonb), raw_response (jsonb), created_at

All queries scoped to `user_id` per the backend's manual-scoping rule
(`app/store.py`).

---

## 8. Prerequisites still owed before build

1. ~~**IV / vol-crush analysis** (§3.2)~~ — **DONE (2026-07-09)**, see
   `docs/fomc-options-iv-study.md`. Result: single-leg 0DTE PUT/CALL bets into
   the Fed are the *worst* structure (expire worthless 40–60% of meetings, win
   ~30%); long straddles bleed (9-day median −5.5%, win 27%); market prices
   Fed-day vol about right (implied 0.68% ≈ realized 0.73%). **Reframes the
   feature: risk-controlled defined-risk executor, NOT a candle-prediction
   option-buyer.** The proposal agent must not auto-buy single-leg directional
   options; favor short-dated and/or defined-risk structures and size long
   premium as lottery tickets only.
2. **RH options tool schemas** (§2) — unknown until exposed for this account;
   the probe captures them. Blocks the execution adapter.
3. **Encryption key custody** (§5) — decide Secret Manager vs env and the
   revoke mechanics. Blocks credential storage.

---

## 9. Build order (aligned to `trades-architecture.md` milestones)

**Done:** `rh_probe.py` (options confirmed live on the account) · IV/vol-crush
study · options decision framework · Red/Blue/Green architecture.

**Milestone 1 — read-only proposal engine (build now, no gate):**
`UnderlyingContext` tool → decision scaffold → Red/Blue/Green → verdict, surfaced
as proposals in chat / Trades page. `trade_proposals` table for proposals only.

**Milestone 2 — execution (this doc; gate: credential security review):**
1. ~~Encrypted `broker_credentials` + revoke/kill endpoint~~ — **DONE
   (2026-07-23), but pulled forward for the read-only options-insights
   feature only** (see §5 note above), not as part of a full M2 security
   review. Revoke = `POST /broker/disconnect` now also deletes the stored
   credential (`app/store.py::delete_broker_credential`).
2. Capture `place_option_order` / `review_option_order` schemas via one probe round.
   (The read-only schemas — `get_option_chains`/`get_option_instruments`/
   `get_option_quotes` — were captured 2026-07-23 via `scripts/rh_options_probe.py`;
   the order-tool schemas are still uncaptured.)
3. Execution service end-to-end (review→place→record) behind the account gate —
   first real fills, smallest size. `trade_fills` table + Trades-page ledger.
   **Still fully open** — no order-tool wrappers exist, and the credential
   storage above has not had the full M2 security review (key rotation,
   CSRF, audit logging per §6b) it would need before anything can place a
   real trade.

**Milestone 3 — Greeks monitoring / management** (gate: Milestone 2): the
management layer in `trades-architecture.md` §3.

---

## 10. Cross-references
- `docs/` — FOMC candle backtest findings (§3 summary).
- `app/brokers/robinhood.py` — OAuth + MCP client; `list_tools` probe hook.
- `scripts/rh_probe.py` — options-availability probe.
- DESIGN.md — ephemeral-token principle this feature deliberately overrides
  (trades path only).
- StockPilotDocs/KNOWLEDGE_GRAPH.md — add a decisions-log entry when build
  starts (token-storage reversal; account-gated Trades feature).
```
