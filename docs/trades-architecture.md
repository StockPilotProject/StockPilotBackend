# Trades — Master Architecture & Milestones

**Status:** Design. Personal, account-gated options-trading feature. Milestone 1
(read-only proposal engine) is buildable now; Milestones 2–3 gate on a security
review. See the sibling docs for depth.
**Last updated:** 2026-07-09

## Document map
- **This doc** — end-to-end architecture, the Red/Blue/Green layer, the
  monitoring layer, and the milestones. Start here.
- `options-decision-framework.md` — how a *single* proposal is reasoned: the
  decision scaffold, EV formula, Strategy Library, anti-patterns.
- `trades-execution-design.md` — execution pipeline, RH account model, encrypted
  token, guardrails, data model.
- `fomc-options-iv-study.md` — the research the whole stance is grounded in.

---

## 1. End-to-end architecture

```
  User (chat): "I think X moves ..."
        │
        ▼
┌───────────────────────────────────────────────────────────────────────┐
│  MILESTONE 1 — READ-ONLY PROPOSAL ENGINE  (no money, no credential)     │
│                                                                         │
│  ① UnderlyingContext  (read-only fetch)                                 │
│     yfinance → business focus, fundamentals, NEXT EARNINGS date,        │
│                curated+deduped news (type-aware: stock/ETF/index)       │
│     Robinhood → option chains / quotes (IV, Greeks, bid/ask, OI)        │
│                                    │                                    │
│                                    ▼                                    │
│  ② Decision scaffold  (options-decision-framework.md)                   │
│     IV rank → explicit view → defined-risk structure →                  │
│     EV · POP · expected-move-vs-implied · Greeks · costs                │
│                                    │                                    │
│                                    ▼                                    │
│              ┌──────────  SHARED FACTS bundle  ──────────┐              │
│              │  (computed once — all agents argue this)  │              │
│              ▼                                           ▼              │
│         🔴 Red                                       🔵 Blue            │
│         prosecutor: why it LOSES                advocate: why it WINS   │
│              └─────────────────┬─────────────────────────┘              │
│                                ▼                                        │
│         🟢 Green — explains the policy result                            │
│            Decision = deterministic gates + scored checklist            │
│            Red = case against · Blue = case for · Green explains        │
│            ties → no trade; never labels "positive EV"                  │
│                                │                                        │
│      Reject · Insufficient · Reasonable-unproven · No-trade             │
└────────────────────────────────┼───────────────────────────────────────┘
                                 ▼
        Four-way verdict + plain-English explanation  (chat / Trades page)
        Red & Blue cases hidden behind a "Full analysis" expander
                                 │   ◄── you CONFIRM (propose-and-confirm)
┌────────────────────────────────┼───────────────────────────────────────┐
│  MILESTONE 2 — EXECUTION   (after credential security review)           │
│     encrypted refresh token → mint short-lived access token             │
│     review_option_order → place_option_order → record fill              │
│     trade_proposals / trade_fills tables → Trades page ledger           │
└────────────────────────────────┼───────────────────────────────────────┘
                                 ▼
┌────────────────────────────────┴───────────────────────────────────────┐
│  MILESTONE 3 — GREEKS MONITORING / MANAGEMENT                           │
│     poll get_option_positions + get_option_quotes → recompute Greeks    │
│     (Black-Scholes) + P&L → management rules → propose exit/adjust       │
│     (you confirm)                                                       │
└─────────────────────────────────────────────────────────────────────────┘
```

**Design invariant:** the decision scaffold computes every number *once* into a
**shared-facts bundle**; Red, Blue, and Green all receive the identical bundle and
argue over *interpretation, never numbers*. This prevents three LLMs hallucinating
three different EVs.

---

## 1a. UnderlyingContext — the shared data foundation

Read-only, **type-aware** bundle fetched once per query; becomes the shared-facts
input to Red/Blue/Green. **Reusable by the existing evaluation/research agents —
building it upgrades the general product** (keep the trades *verdict* out of
general eval, per the evaluate-don't-recommend principle).

Blocks:
- **Identity** — name, quoteType (stock/ETF/index), sector/industry (stock) or
  category/fundFamily (ETF).
- **Business focus** — `longBusinessSummary` (stock) / fund objective (ETF); none
  for index.
- **Fundamentals** — price, market cap, P/E & forward P/E, beta, 52-wk range,
  dividend. Sparse for index — degrade gracefully.
- **Catalysts / event calendar** — next **earnings** date (stock,
  `earningsTimestamp`) **+ macro event calendar** (next CPI, NFP, FOMC) treated as
  *scheduled volatility events* like earnings. Feed Red's catalyst attack and
  Green checklist #5.
- **Analyst sentiment** — `recommendationKey`/`recommendationMean` (1–5 scale),
  # analysts, buy/hold/sell distribution (`.recommendations`), upgrade/downgrade
  momentum (`.upgrades_downgrades`), price targets low/mean/high vs current.
  **A data point, not a recommendation** (lagging sell-side).
- **Macro context** — regime read from **FRED** (inflation trend, unemployment,
  rate/Fed-funds stance) as *labeled background*; **VIX9D vs VIX** as a cheap
  "event-soon" proxy. **Weighted by the underlying's macro-sensitivity** (index /
  rate-sensitive sectors = first-class; idiosyncratic single names = secondary).
  **Event-risk + regime only — never a directional oracle;** Red may challenge any
  macro/sentiment *directional* claim.
- **Options data (RH)** — chains, quotes (IV, Greeks, bid/ask, OI).
- **News** — recency-filtered, deduped, LLM-summarized to trade-relevant items +
  sentiment. **Never dumped raw.**

Data sources: yfinance (`.info`, `.news`, `.recommendations`, `.upgrades_downgrades`,
`.analyst_price_targets`, option chains) · Robinhood MCP (option tools,
`get_earnings_calendar`) · **FRED** (macro series) · fixed CPI/NFP/FOMC calendars ·
VIX family.

Discipline & gaps:
- Sentiment & macro are **context/data-points, not signals.** The *directional*
  edge from them needs **consensus-vs-actual (surprise)** data — still owed (the
  surprise-vs-expected gap). The calendar + regime pieces are what we can build now.
- Type-aware: an index has no earnings/focus/fundamentals — lean on macro + VIX.
- **Provenance & freshness (P1):** every field carries a **source + timestamp**;
  define source priority (RH > yfinance for prices/quotes; FRED for macro),
  disagreement handling, and retry/failover on missing data. **Persist the exact
  market-data snapshot + model version with each proposal** — otherwise the outcome
  ledger is not auditable or reproducible.

---

## 1b. Chat query modes & routing

Two read-only chat interactions (both Milestone 1; only execution is gated):

- **Analysis / comparison** — *"which SPX option is better now?"*, *"compare a long
  call vs a spread on X"*. Pull the live chain for a chosen expiry, build a
  **candidate board** (long/short call/put + defined-risk spreads at/around ATM),
  score each on a **multi-axis** basis — cost/credit, breakeven, **capital at risk
  (max loss)**, **R:R**, POP, break-even win rate, **worst-case / tail loss**, and
  full-payoff-sim EV. **Never rank on a single scalar:** POP alone surfaces the
  highest-tail-risk trades (sample 2026-07-12: a 98%-POP wide put-credit spread had
  R:R 0.02 — risking $541 to make $9). Present a **view-conditioned** comparison
  **normalized to capital at risk**, and **lead with "no trade" when no
  direction/horizon/vol view is supplied** (comparing a debit vs a credit spread is
  meaningless without a view). No single proposal is committed. Also bans naked
  shorts and flags high-POP traps (e.g. an 87%-POP spread needing 91% to break even).
- **Proposal** — *"buy me a put on X"*, *"I'm bullish NVDA"*. Runs the full scaffold
  → both-sides + policy → a single `OrderProposal` + **four-way verdict**
  (policy-decided, agent-explained) → propose-and-confirm.

**Routing:** add trades intents to the existing 7-intent router (README.md),
**account-gated** so they only classify for the allowlisted user:
`trade_analysis` (comparison board, no proposal) and `trade_proposal`
(scaffold → both-sides + policy → confirm). Everyone else never hits these paths.

---

## 2. The Red / Blue / Green layer (both-sides + deterministic policy)

**The decision is made by deterministic policy, not by the agents.** A policy
engine computes the verdict from **hard gates + a numeric scored checklist**; the
three LLMs only *explain*. Red builds the strongest case *against*, Blue the
strongest case *for*, and Green states the policy result in plain English (and may
suggest an alternative structure). This stops three LLMs from making a subjective
claim sound credible — **they present, they do not adjudicate.** It *is* the
product's "present both sides" principle made explicit; value = transparency and
bias-checking, not alpha.

### 🔴 Red — prosecutor · presents the case against
| Attack vector | Checks |
|---|---|
| Volatility against you | Buying at high IV rank (paying the crush) / selling at low IV rank (thin premium) |
| Implied ≥ realized | Move needed is already priced in; underlying rarely moves that far |
| Theta / timing | Too little time; too much decay; wrong side of an event |
| Weak POP / RR | Low probability of profit; risk/reward needs an unrealistic win rate |
| Costs & liquidity | Wide bid/ask, low OI — edge dies in slippage |
| Catalyst risk | **Earnings / FOMC / CPI inside the option's life** (from UnderlyingContext) → gap through defined risk |
| Concentration | Adds to existing portfolio delta/theta; over-weight one name/direction |
| "Cash beats this" | Capital better idle than in a marginal trade |

### 🔵 Blue — advocate · presents the case for
| Support vector | Checks |
|---|---|
| Volatility edge for you | Selling rich IV (harvest crush + theta) / buying genuinely cheap IV |
| Market-implied math | POP × payoff after costs; thesis-required move vs market-implied (never a *positive-EV* claim) |
| Thesis–Greek alignment | Structure's vega/theta sign matches the stated view |
| Defined, survivable risk | Max loss known, sized within cap |
| High-probability structure | e.g. OTM credit spread ~70% POP for acceptable payoff |
| Liquidity fine | Tight spread, adequate OI |
| Context / catalyst support | Fundamentals, news, analyst targets, technical confluence back the move |

### 🟢 Green — states the policy result (does not judge)
The **decision is deterministic** — a policy engine runs, Green only explains it:

**Layer 1 — Hard gates (any failure → Reject; deterministic, numeric thresholds in
`options-decision-framework.md`):**
1. Risk defined & capped? 2. Break-even math computed (market-implied EV shown,
**never labeled 'positive'**)? 3. Sized within per-trade + concurrent caps?
4. Liquidity above threshold? 5. Greek sign matches the vol/time thesis?

**Layer 2 — Scored checklist (numeric):**
1. Volatility on our side (IV rank)? 2. POP vs required break-even win rate?
3. Greeks match thesis? 4. Required move ≤ realistic realized? 5. Untamed catalyst
(earnings/Fed)? 6. Portfolio fit / concentration? 7. Beats the 'do nothing' baseline?

**Primary output — exactly one of four (never 'positive EV'):**
- **Reject** — fails a gate / poor break-even math. Show reason, required move,
  market-implied move, worst-case loss.
- **Insufficient thesis** — no view supplied → ask for direction, target, expiry,
  and vol/event view.
- **Structurally reasonable, edge unproven** — clears the gates, but we **do not
  claim positive EV**. Show the trade-off, break-even, liquidity, and a *small-risk*
  suggestion. Evidence strength: **unvalidated**.
- **No trade / shares may fit better** — the view lacks bounded timing, or options
  add no value.

Green may attach a *Revise* suggestion (a better-fitting structure) to any outcome.
**Risk-averse tilt:** ties → no trade; the cost of a bad trade exceeds the cost of
missing a good one (implied ≈ realized). A modeled edge is promoted to a positive-EV
claim **only after out-of-sample calibration** — never before.

### Presentation (UI)
Show **only the four-way verdict + a plain-English explanation** in the main
chat / Trades view — the outcome, the key numbers (**market-implied** break-even &
EV, POP, max loss, required move), and the honest one-liner. **Never display a
'positive EV' label** — at most "structurally reasonable, edge unvalidated."
The **Red and Blue cases live behind a "Full analysis" expander** — consistent with
the evaluation agent's existing "Full analysis" view (CLAUDE.md §1).

---

## 3. Monitoring / management layer (Milestone 3)

Entry and management are different subsystems. Once a position is open the Greeks
drift, so we monitor continuously and manage against rules:

| Watch | Trigger to act |
|---|---|
| Delta drift | Directional exposure beyond plan / short strike tested |
| Gamma | Unstable delta near expiry (the 0DTE danger) |
| Theta | Decay vs plan |
| Vega | IV spike/collapse — reassess after events |
| P&L + DTE | Profit target (e.g. 50% of max credit), loss limit, or ~21 DTE → close/roll |

Mechanics: poll `get_option_positions` + `get_option_quotes`, recompute Greeks
with the Black-Scholes pricer (reused from the IV study) or use RH-returned
Greeks, evaluate rules, and **propose** an exit/adjustment for confirmation.

---

## 4. Milestones

**Milestone 1 — read-only proposal engine (build now).** UnderlyingContext tool +
decision scaffold + Red/Blue/Green + Green verdict, surfaced as proposals in chat /
Trades page. No token storage, no order placement. Lets us validate the brain's
verdicts before any dollar is at risk. Gates: none (all read-only).

**Milestone 2 — execution.** Encrypted refresh-token storage + revoke/kill switch,
capture `place_option_order`/`review_option_order` schemas via one probe round,
review→place→record pipeline, trades tables, Trades-page ledger.
**Gate: credential security review** (token at rest is the largest new attack
surface — see execution-design §5).

**Milestone 3 — Greeks monitoring / management.** The layer in §3.
Gate: Milestone 2 (needs open positions).

---

## 5. Cross-references
- `options-decision-framework.md` — scaffold, EV formula & the implied-vol trap,
  expected-vs-implied move, technical confluence, Strategy Library, anti-patterns.
- `trades-execution-design.md` — RH account model, encrypted token, guardrails,
  data model, account gating.
- `fomc-options-iv-study.md` — grounding research (single-leg bleeds; implied ≈
  realized; IV crush = vega).
- DESIGN.md — five-pillar learning vision (Strategy Library, Outcome Ledger).
