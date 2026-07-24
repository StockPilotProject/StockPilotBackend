# Options Decision Framework — Trade-Proposal Agent

**Status:** Design. Defines the reasoning scaffold + starter Strategy Library the
trade-proposal agent runs. No execution code yet (see `trades-execution-design.md`).
**Last updated:** 2026-07-09

---

## 1. Purpose & stance

This is the fixed reasoning process the proposal agent runs to turn a plain-English
view ("I think the market drifts up into next week") into a **correctly-structured,
correctly-sized, defined-risk options proposal** — or an honest **"don't trade"**.

The stance, grounded in our own research (`fomc-options-iv-study.md`):
- **The agent's value is discipline and translation, NOT alpha.** Implied ≈ realized
  at the index level — there is no easy edge to print. The win is avoiding the
  negative-expectancy trades a human is tempted into, and structuring the rest with
  defined risk.
- **The highest-value output is often "no trade" or "this is a bad idea, here's the
  math."** The agent must be willing to talk the user *out* of a trade.
- **Never emit a "positive EV" verdict.** At market-implied vol, EV ≈ 0 (minus
  costs); a positive claim needs a *validated* edge we do not have yet. The primary
  output is exactly one of four (see `trades-architecture.md` §2 Green): **Reject ·
  Insufficient thesis · Structurally reasonable but edge unproven · No trade / shares
  may fit better.** Always show market-implied break-even + thesis-required move +
  **evidence strength: unvalidated** — never a bare "positive EV."
- Aligns with the product principle (evaluate, don't recommend): every proposal
  presents thesis + market-implied EV + max loss + both-sides honestly; the user
  confirms (see trades-execution-design.md §5, propose-and-confirm).

---

## 2. Hard rules (guardrails baked into the reasoning, not bolted on)

1. **Defined risk only.** Every structure has a known, capped max loss. No naked
   short options, no uncapped legs — ever. (A short put/call alone is banned even
   though the broker allows it.)
2. **Ground every number in live data.** IV, IV rank, Greeks, bid/ask, and
   liquidity come from Robinhood (`get_option_chains`, `get_option_quotes`,
   `get_option_instruments`, `get_option_historicals`) and VIX for context. The
   LLM **reasons over** fetched numbers; it never invents them.
2b. **Model costs.** Use live bid/ask (mid → worst-case). A trade whose edge
   dies inside the spread is a no-trade.
3. **Refuse the known-bad trades** (§6 anti-patterns) outright.
4. **Explain in plain English.** The user is newer to options — every proposal
   states the thesis, the Greek exposures, EV, max loss, breakeven, and what has
   to happen to win/lose.

---

## 3. The reasoning scaffold (fixed sequence — the agent runs these in order)

**Step 0 — Should this be an options trade at all?**
Sometimes the right answer is shares, or nothing. If the view has no clear
direction/magnitude/timing, stop and say so.

**Step 0.5 — Pull UnderlyingContext** (read-only, type-aware; full spec in
`trades-architecture.md` §1a). yfinance → business focus, fundamentals, **next
earnings date**, **analyst sentiment** (consensus + buy/hold/sell distribution +
upgrade/downgrade momentum + price targets), curated+deduped news. FRED/calendars
→ **macro context** (CPI/NFP/FOMC event calendar + regime read), weighted by the
underlying's macro-sensitivity. Robinhood → option chains/quotes (IV, Greeks,
bid/ask, OI). Becomes the shared-facts bundle so Red/Blue/Green argue the same
context. Sentiment & macro are **context/data-points, not directional signals**;
news is filtered to trade-relevant items — never dumped raw.

**Step 1 — Read the volatility regime.**
Pull IV rank/percentile, the event calendar (`get_earnings_calendar`, FOMC/CPI,
and the earnings date from Step 0.5), and short-vs-long IV (term structure).
Output a one-line regime read:
*"IV rank 72, FOMC in 2 days → options expensive, event-inflated."*

**Step 2 — Form the explicit view.** Force a value on all four axes:
- **Direction:** bullish / bearish / neutral
- **Magnitude:** how big (in %) and to what level
- **Timing:** by when / which expiry
- **Volatility:** do I expect IV to rise or fall?

**Step 3 — Select the structure** via the Strategy Library (§4): map
*(direction × vol regime)* → the defined-risk structure that fits. Pick strikes by
delta (delta ≈ probability of finishing ITM) and expiry by the timing view.

**Step 4 — Quantify** from live quotes (see §3b for the EV formula and its trap):
- max loss, max profit, breakeven(s)
- probability of profit (POP)
- expected value (EV) **after** bid/ask
- **expected move vs implied move** — implied move ≈ `S × IV × √(T/365)` (or the
  ATM straddle price); compare to *our* fundamentally/technically estimated move.
  A trade only has edge if our move estimate differs from the market's implied.
- net Greek exposure (is this long or short vega/theta? does that match Step 2?)
- **technical confluence** — support/resistance levels for strike placement and
  direction confirmation ("sell the put spread below support"; "price at
  resistance → required up-move unlikely"). Feeds Blue/Red as concrete evidence.

**Step 5 — Size it.** Risk-based: `contracts = (account × risk_per_trade%) ÷
max_loss_per_structure`. Cap risk_per_trade (e.g. 1–2% of the *agentic* account,
which is separately funded — see trades design §2), cap total concurrent defined
risk, respect the daily kill-switch.

**Step 6 — Sanity gates (reject if any fail):** undefined risk · negative EV after
costs · illiquid (wide spread / low open interest) · exceeds sizing caps ·
structure's Greek sign contradicts the vol view.

**Output:** structured `OrderProposal` + plain-English rationale + the **four-way
verdict** (Reject · Insufficient thesis · Structurally reasonable-edge unproven ·
No trade / shares) — **never a "positive EV" label** — never executes
(propose-and-confirm).

---

## 3b. Expected value — the formula and its trap

**General:** `EV = Σ [ probability(outcomeᵢ) × payoffᵢ ] − transaction costs`

**Practical (defined-risk vertical, held to expiry):**
```
EV ≈ POP × MaxProfit − (1 − POP) × MaxLoss − fees
```
**POP** from the lognormal terminal-price distribution:
```
POP = N(d₂),   d₂ = [ ln(S₀ / Breakeven) + (μ − σ²/2)·T ] / (σ·√T)
```
The break-even win rate (EV = 0) is `MaxLoss / (MaxProfit + MaxLoss)`.
_Example: credit $1.20 / max loss $3.80 → need POP ≥ 76%._

**The trap (this is the whole game):** if you plug the option's **own implied
vol** into σ, POP ≈ the break-even win rate, so **EV ≈ −fees, always** — the
market is efficient (our Fed study: implied ≈ realized). **EV is positive only
when you input a distribution that differs from the market's** — a lower σ (sell)
or a directional drift μ the market isn't pricing. *That difference is the edge,
and it must be justified by the Step 4 fundamental/technical analysis.*

**Consequence for the agent:** report EV **both ways** — "at market-implied
probabilities EV = −$X (the cost); this trade needs POP ≥ Z% to clear zero — is
our thesis strong enough to justify that tilt?" Red attacks the justification;
Green demands it be concrete (a named catalyst, a specific level), not vibes, and
defaults to no-trade when it's weak. Given edges are small and rare, treat any
positive-EV claim with skepticism.

**v1 rule (P0) — never output a "positive EV" verdict.** Show (a) market-implied
break-even & EV, (b) the thesis-required move/probability, and (c) **evidence
strength: unvalidated.**

**EV method (P1) — full-payoff simulation, not the binary screen.** Compute EV as
the **full expiry payoff integrated over the distribution implied by the actual
option chain (per-strike IV / the volatility smile), with entry + exit costs.** The
binary `POP × MaxProfit − (1−POP) × MaxLoss` form is a **rough screen only** —
confirmed live (SPX, 2026-07-12): binary vs full-sim EV diverged by **10–30 pts
($1,000–$3,000 per contract)** and even **flipped sign** on the put credit spread.
Using a single ATM IV in the sim (ignoring skew) left a residual error — i.e. the
sim **must use per-strike IV.** Never gate on the binary number; use it only for a
first-pass sign/sanity screen.

---

## 3c. Deterministic gate thresholds (P1 — grounded in live samples 2026-07-12)

Every gate is numeric: defined input · threshold · missing-data behavior · rejection
reason. **Any required input missing or stale → the gate fails closed** (Reject or
Insufficient thesis); it never silently passes.

**Liquidity (per leg)** — from sampled ATM ~30DTE calls:
- Relative bid/ask spread `(ask−bid)/mid`: **≤5% pass · 5–15% caution (size down) ·
  >15% Reject.** Anchors: SPY 0.3%, SOFI 0.7%, SPX 1.2%, AAPL 3.4%, MSFT 4.3%,
  F 6.0% (cheap-name caution), **HIMS 36.8% → Reject.**
- Open interest per leg: **≥100 pass · <50 Reject** (HIMS OI 46 → Reject); volume > 0 preferred.
- Cost model: fill at **mid; worst-case = mid ± ½·spread** per leg (slippage).

**Move / EV**: required break-even move ≤ the underlying's implied move
`S × IV × √(days/365)`; Reject if required exceeds implied by a set margin. EV via
the §3b full-payoff sim (never the binary number).

**Sizing**: `contracts = ⌊(agentic account × risk%) ÷ max_loss_per_structure⌋`,
risk% ≤ 1–2%; total concurrent defined risk ≤ cap; downsize/Reject if over.

**IV rank (exact def)**: `(IV_today − IV_min₂₅₂d) ÷ (IV_max₂₅₂d − IV_min₂₅₂d) × 100`,
lookback = **252 trading days**, source = the underlying's ATM 30-day IV series
(VIX-family for the index). Prefer **IV percentile** (% of days below today) as the
outlier-robust variant; **store which was used** on the proposal.

**Board ranking**: never rank on a single scalar — POP alone surfaces the
highest-tail-risk trades (sample: a 98%-POP wide put-credit spread had R:R 0.02,
risking $541 to make $9). See architecture §1b for the multi-axis, view-conditioned
comparison.

---

## 4. Strategy Library (starter) — *view × vol regime → structure*

The core mapping. Rows = directional view; split by IV regime. **All defined-risk.**
**Treat this as a screening heuristic, not a deterministic selector** — it ignores
skew, term structure at the chosen expiry, event-specific IV, liquidity, and tail
risk, which strike/expiry selection must still check. **Nothing in this library is
validated for positive expectancy** (the FOMC study is evidence *against* naive
long-premium, not *for* these structures); every row is a hypothesis, logged to the
outcome ledger and trusted only after calibration. IV rank still needs an exact
lookback / window / source definition before use (owed).

| View | Low IV rank (options cheap → buy) | High IV rank (options expensive → sell) |
|---|---|---|
| **Bullish** | **Bull call (debit) spread** — buy near-money call, sell higher call. Pay a debit while premium is cheap; capped both ends. | **Bull put (credit) spread** — sell a put spread *below* price. Collect premium, profit from theta + IV crush (short vega), win if price holds above the short put. |
| **Bearish** | **Bear put (debit) spread** — buy near-money put, sell lower put. | **Bear call (credit) spread** — sell a call spread *above* price. Collect premium, short vega/theta. |
| **Neutral** (expect little movement) | Usually **no trade** — premium too thin to sell, no reason to buy. (Or a *calendar* if you specifically expect IV to *rise*.) | **Iron condor** — sell an OTM put spread + an OTM call spread. Harvest theta + IV crush on the "nothing happened" outcome, defined risk. The classic post-event vol-crush trade. |

**Volatility-first overrides** (when the *vol* view dominates direction):
- **Expect IV to rise** (calm now, known event ahead): long-vega, defined-risk —
  **calendar / diagonal spread** (sell short-dated, buy longer-dated).
- **Expect IV to fall** (crush after an event): short-vega, defined-risk —
  **credit spread / iron condor**.
- **Expect a big move, direction unknown, and IV is genuinely cheap vs the
  expected move** (rare): **long straddle/strangle** — but flag hard: our Fed
  study shows this usually *loses* into scheduled events because IV is already
  bid up. Default to skepticism.

---

## 5. Worked example (the scaffold in action)

User: *"I think SPX grinds slowly higher over the next month."*
- **Step 1:** IV rank 68 → options expensive. No major event in window.
- **Step 2:** direction bullish · magnitude small (a drift, not a rally) · timing ~30d
  · vol: likely to *fall* from here.
- **Step 3:** bullish + high IV → **bull put credit spread** (Library).
- **Step 4:** sell 30-delta put / buy the strike below. Credit $1.20, width $5 →
  max profit $1.20, max loss $3.80, breakeven = short strike − $1.20, P(profit)
  ≈ 70% (1 − 0.30). Short vega + positive theta → matches the "IV falls, slow
  drift" view. EV after bid/ask ≈ slightly positive.
- **Step 5:** account $10k, risk 1.5% = $150 → 1 contract ($380 max loss > $150 →
  drop to a narrower width or pass; agent flags the sizing tension honestly).
- **Output:** "Bull put spread, defined risk, wins if SPX holds above X; you're
  betting it *doesn't fall*, not that it rallies. Or don't trade — the edge is thin."

Contrast the anti-pattern: the same user buying a **naked 30-delta call** into high
IV — pays for inflated premium, bleeds theta, loses on any IV drop. The agent
**rejects** this and explains why.

---

## 6. Anti-patterns the agent must refuse

- **Single-leg directional 0DTE bets into events** (proven negative EV in
  `fomc-options-iv-study.md`: expire worthless 40–60% of meetings).
- **Naked short options** (undefined risk).
- **Buying options at high IV rank and "hoping"** — paying for the crush.
- **Trades whose EV dies in the bid/ask** (illiquid strikes, 0DTE spreads).
- **Any structure whose vega/theta sign contradicts the stated vol view.**

---

## 7. Grounding & the learning loop

- **Data:** Robinhood option tools (chains, quotes, instruments, historicals) +
  VIX family for IV context. Confirmed available on the account (trades design §2).
- **Outcome ledger** (maps to the five-pillar vision in DESIGN.md): log every
  proposal — the view, the IV regime, the structure, the *claimed* EV — then the
  actual outcome. Over time this calibrates the agent and, critically, surfaces
  when a supposed "edge" isn't real (the same honesty loop the product is built
  on). Pattern Observations + Outcome Ledger pillars.
- **Validate before trusting:** any structure/strategy added to the Library gets
  backtested first (as we did for the Fed), never shipped on intuition.

---

## 8. Limitations / open questions

- **EV estimation is approximate.** Delta-as-probability and mid-price EV are
  rough; a proper vol model would sharpen it. Treat EV as a sanity filter, not a
  precise forecast.
- **No surprise-vs-expected signal yet.** The real directional driver around
  events (a priced-in hike ≠ a surprise hold) needs Fed-funds-futures /
  consensus data — not in this framework yet.
- **Strategy Library is a starter**, index/liquid-underlying oriented. Single-name
  earnings, skew trades, and ratio structures are out of scope until validated.
- This is a **decision scaffold, not proven alpha.** Its job is to keep trades
  disciplined and defined-risk, and to refuse the bad ones — not to beat the market.

---

## 9. Cross-references
- `trades-execution-design.md` — execution pipeline, propose-and-confirm, sizing
  caps, kill-switch, account model (separately-funded agentic account).
- `fomc-options-iv-study.md` — the research this framework's stance is built on.
- DESIGN.md — five-pillar learning vision (Strategy Library, Outcome Ledger,
  Pattern Observations) this maps onto.
