# Trades / Options-Analysis — Backlog

Parked work for the personal options-trading feature. Research is essentially
complete on free data; build has started (M1). Evaluation-side work is the active
thread as of 2026-07-17 — this backlog is what to resume when returning to trades.

Design docs: `trades-architecture.md` (master), `options-decision-framework.md`,
`trades-execution-design.md`, `research-test-log.md`, `fomc-options-iv-study.md`.

---

## Status snapshot
- **Research:** done on free data. One robust, cost-surviving, out-of-sample-stable
  edge found — the **variance risk premium** via defined-risk short premium (iron
  condor ~1σ, 30–45 DTE). **Not labeled "positive EV"** (modeled prices + structural
  −100% tail). Only remaining validation is TC-15 (real option prices, needs vendor).
- **Build:** M1 started. ✅ `UnderlyingContext` tool built + wired into the evaluation
  agent. Everything else below is pending.
- **RH:** options confirmed live on the agentic account (read-only probe).

---

## Milestone 1 — read-only proposal engine (no money, no credentials)
- [x] `UnderlyingContext` tool (structured + `@tool`, type-aware) — DONE 2026-07-17
- [ ] `trade_analysis` board — option-chain comparison via yfinance chains; multi-axis,
      **normalized to capital-at-risk**, view-conditioned, lead with "no trade"; four-way
      verdict per structure. Reuses `UnderlyingContext`.
- [ ] Decision scaffold — IV regime → view → structure → EV/POP/expected-move → sizing;
      surfaces the defined-risk structures.
- [ ] Red / Blue / Green layer — present case-for/against; **deterministic policy** engine
      computes the four-way verdict (Reject · Insufficient thesis · Structurally
      reasonable-unproven · No trade). Never "positive EV."
- [ ] Presentation — Green verdict + plain-English up front; Red/Blue behind a
      "Full analysis" expander.
- [ ] Chat routing — new **account-gated** intents `trade_analysis` / `trade_proposal`
      on the existing 7-intent router.
- [ ] Frontend **Trades** page (separate repo) — account-gated nav + board/proposal render.
- [ ] `trade_proposals` table (proposals only, no execution).

## P1 — grounded specs to implement (encoded in docs, need code)
- [ ] **Full-payoff EV simulation** over the chain-implied **per-strike-IV** distribution
      + entry/exit costs (binary formula is a screen only — off $1–3k/contract).
- [ ] **Deterministic gate thresholds** (from `options-decision-framework.md` §3c):
      rel-spread ≤5%/5–15%/>15%, OI ≥100/<50, sizing 1–2%, fail-closed on missing data.
- [ ] **IV rank** exact compute (252-day; index via VIX; single-name historical IV owed).
- [ ] **Data provenance** — persist exact market-data snapshot + model version per proposal.
- [ ] **FRED macro block** + macro event calendar (CPI/NFP/FOMC) in `UnderlyingContext`.
- [ ] **LLM news-sentiment / curation** in `UnderlyingContext` (currently curated headlines only).

## Milestone 2 — execution (GATE: credential security review)
- [ ] Encrypted refresh-token storage + revoke/kill switch.
- [ ] Capture `place_option_order` / `review_option_order` schemas (one probe round).
- [ ] Execution service: re-quote → review → place → record; confirm-gated.
- [ ] `trade_fills` table + Trades-page ledger.
- [ ] **P2 safety** (`trades-execution-design.md` §6b): quote-staleness/TTL + re-quote,
      limit+slippage, idempotency nonce, atomic state machine, multi-leg atomicity,
      portfolio stress (concentration/event-clustering/BP reservation), token ops
      (rotation, CSRF, **durable disabled flag checked before every submit**).

## Milestone 3 — Greeks monitoring / management (GATE: M2)
- [ ] Poll positions + quotes → recompute Greeks + P&L → management rules
      (50% profit / 21 DTE / breach) → propose exit/adjust (confirm-gated).

## Research backlog (validation)
- [ ] **TC-15 — real historical option prices** (skew + true bid/ask). The decisive test
      to confirm the VRP edge. Needs a vendor: **ORATS / CBOE DataShop / Polygon**.
- [ ] TC-16 — single-stock validation (data-limited without a vendor).
- [ ] TC-18 — surprise-vs-expected FOMC (Fed-funds-futures consensus) → directional driver.
- [ ] TC-19 — managed exit (50% / 21 DTE) vs held-to-expiry — does it cut the tail?
- [ ] TC-20 — high-IV-rank-only selling with an adequate sample.

## Notes / decisions to honor when resuming
- **Propose-and-confirm** always; account-gated to the primary user; **defined-risk only**
  (no naked). General stock evaluation stays **verdict-free** — Green's verdict is
  trades-only. Backtest scripts live in scratchpad (not committed); reproduce from
  `research-test-log.md`.
