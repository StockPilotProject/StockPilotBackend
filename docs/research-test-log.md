# Research Test Log — options / backtest experiments

Every empirical test run for the trades feature: the thesis (our "bid" going in),
the inputs, and what actually turned out. Newest work builds on older.

**Global caveats (apply to all backtests unless noted):**
- **Modeled option prices** — entries priced with Black-Scholes at VIX (single IV,
  **no skew**), not real historical chains. Real bid/ask + skew are the biggest open
  gap (see TC-15). Numbers are estimates, optimistic vs. reality.
- **Leakage-free scoring** — as-of-date inputs use only prior data; only the actual
  underlying *exit* price (legitimately known now) touches the payoff.
- **SPX index only**; P&L expressed as % of capital-at-risk; held to expiry
  (SPX cash-settled → no exit spread).

## Summary

| TC | Test | Thesis (our bid) | Outcome | Held? |
|----|------|------------------|---------|-------|
| 01 | FOMC S&P, 12mo (8 mtgs) | maybe a candle pattern | red streak, but tiny sample | ⚠️ noise |
| 02 | FOMC S&P, 10.5y (85) | no reliable day-of edge | T0 −0.12% (p=.52); cuts −1.59% (p=.04); days 30% wider | ✅ |
| 03 | FOMC IV-crush / options | buying into Fed loses | single-leg 0DTE worst (worthless 40–60%); implied≈realized | ✅ |
| 04 | Live SPX option board | "best option" needs a view | 87%-POP spread needs 91% → trap; no-trade w/o view | ✅ |
| 05 | Binary vs full-sim EV | binary is a rough screen | off $1k–3k/contract, flipped sign | ✅ |
| 06 | Liquidity thresholds | need real numbers | SPY 0.3% … HIMS 36.8%/OI46 | ✅ set |
| 07 | Board normalization | can't rank on one scalar | POP ranks the 0.02-R:R steamroller #1 | ✅ |
| 08 | Backtest proof-of-method | can score leakage-free | flat month; sellers won; IV-rank steer wrong | ✅ method |
| 09 | Multi-window 2023–26 (37) | do structures have edge? | VRP visible; call-debit +36% = bull drift | ⚠️ confounded |
| 10 | Multi-regime 2018–26 (102) | does seller edge survive crashes? | VRP robust (84%); call-debit = beta; tail real | ✅ |
| 11 | Cost-adjusted | costs will haircut it | condor +7.6%/86% at $1/leg — **survives** | ✅ |
| 12 | Cost-sensitivity sweep | where does edge die? | condor breakeven ~$4.5/leg, put-credit ~$3.5 | ✅ |
| 13 | Strike-distance (1σ vs 1.5σ) | further OTM = safer | 1.5σ cuts tail (−56%) but kills edge (+1.3%) | ✅ tradeoff |
| 14 | DTE (14/30/45d) | DTE matters? | all ~+6–8%, tail persists | ✅ minor lever |
| 17 | Walk-forward out-of-sample | is the edge period-fit? | positive every year (9/9); OOS +6.6% vs IS +8.6% | ✅ robust |
| 15,16,18–21 | *Planned* — see below | | | ⏳ |

---

## Details

### TC-01 — FOMC S&P reaction, last 12 months (8 meetings)
- **Thesis:** is there a candle pattern before/after Fed decisions?
- **Inputs:** ^GSPC daily around 8 FOMC decision dates.
- **Outcome:** S&P closed red ~7 of 8 decision days; T0 mean ≈ −0.27%.
- **Verdict:** looked like a pattern — **small-sample noise** (disproven by TC-02).

### TC-02 — FOMC S&P reaction, 10.5 years (85 meetings)
- **Thesis:** the day-of timing pattern won't survive scale.
- **Inputs:** ^GSPC daily, all scheduled FOMC decisions 2016–2026, hand-labeled action.
- **Outcome:** decision-day return **−0.12%, not significant (p=0.52)**; pre-drift n.s.
  By action: hike +0.03%, **cut −1.59% (significant, p=0.043)**, hold +0.11%.
  Decision-day range **1.44% vs 1.11%** normal (~30% wider).
- **Verdict:** ✅ no timing edge; **cuts sell off** (counterintuitive, significant);
  the reliable effect is *volatility*, not direction.

### TC-03 — FOMC IV-crush / options study
- **Thesis:** buying options into the Fed loses after IV crush + theta.
- **Inputs:** ^GSPC + VIX9D (2011+) / VIX1D (2023+); BS-modeled straddles & single legs.
- **Outcome:** VIX9D crush median −5.2% (fell 65%); 9d straddle median **−5.5%, win 27%**;
  0DTE straddle median −1.5%, win 50%; **single-leg 0DTE CALL median −100% (worthless
  62%)**, PUT median −94%; implied 0.68% ≈ realized 0.73%.
- **Verdict:** ✅ single-leg 0DTE directional = worst structure; no free lunch;
  IV crush = a vega loss.

### TC-04 — Live SPX option board ("which option is better now?")
- **Thesis:** no "best" option without a view; high POP is a trap.
- **Inputs:** live ^SPX chain, 30 DTE, spot 7575, IV ~12–13%.
- **Outcome:** long call/put POP ~35%; naked shorts unlimited risk (banned);
  **put credit spread 87% POP but needs 91% to break even (negative)**; call debit
  least-bad if mildly bullish.
- **Verdict:** ✅ no-trade without a view; high-POP-trap confirmed on live data.

### TC-05 — Binary EV vs full-payoff simulation
- **Thesis:** the binary `POP×maxP−(1−POP)×maxL` is only a rough screen.
- **Inputs:** live SPX board; full payoff integrated over the lognormal.
- **Outcome:** binary vs full-sim gap **10–30 pts ($1,000–$3,000/contract)**; put
  credit spread **flipped sign** (binary −17 vs sim +1.4). Residual (sim ≠ 0) = **skew**.
- **Verdict:** ✅ never gate on binary EV; use full-payoff sim with **per-strike IV**.

### TC-06 — Liquidity thresholds
- **Thesis:** "wide spread / adequate OI" needs real numbers.
- **Inputs:** ATM ~30DTE call across ^SPX, SPY, AAPL, MSFT, F, SOFI, HIMS.
- **Outcome:** rel bid/ask spread — SPY 0.3%, SOFI 0.7%, SPX 1.2%, AAPL 3.4%,
  MSFT 4.3%, F 6.0%, **HIMS 36.8% (OI 46)**.
- **Verdict:** ✅ gates set — rel spread ≤5% pass / 5–15% size-down / >15% reject;
  OI ≥100 pass / <50 reject.

### TC-07 — Board normalization / capital-at-risk
- **Thesis:** you cannot rank calls/spreads/condors on a single scalar.
- **Inputs:** live SPX board; POP, R:R, max loss, full-sim EV.
- **Outcome:** ranking by **POP** put a **98%-POP wide put-credit spread (R:R 0.02,
  risk $541 to make $9)** at #1 — the max-tail-risk trade.
- **Verdict:** ✅ multi-axis, capital-at-risk-normalized, view-conditioned ranking.

### TC-08 — Backtest proof-of-method (single window, entry 2026-05-08)
- **Thesis:** we can run the engine as-of a past date, leakage-free, and score it.
- **Inputs (as-of entry):** SPX 7399, VIX 17.2, IV rank 21%, implied 5.01%, 31d.
- **Outcome (actual exit 2026-06-08):** SPX 7406 (**+0.09%, flat**); realized 0.09% ≪
  implied 5.01%. P&L: call debit −95%, straddle −98%, **put credit +7%, iron condor +17%**.
  IV-rank rule said "buy" — **wrong**.
- **Verdict:** ✅ method works; sellers won the flat month; no-trade was right; **IV rank
  did not predict realized move**.

### TC-09 — Multi-window harness, 2023–2026 (37 windows)
- **Thesis:** measure whether structures have edge over many windows.
- **Inputs:** non-overlapping ~30d windows, BS-at-VIX entries, actual exits.
- **Outcome:** straddle mean −17.6%; **call debit +36.3%**; put credit +3.7% (win 95%);
  iron condor +6.6% (win 81%). Realized < implied **78%** (implied 5.23 vs realized 3.49).
- **Verdict:** ⚠️ VRP visible, but **call-debit +36% = bull-market drift** (confounded);
  single calm regime; tail hidden.

### TC-10 — Multi-regime harness, 2018–2026 (102 windows)
- **Thesis:** does the seller's premium survive real crashes?
- **Inputs:** 2018–2026 (incl. Q4-18, COVID-20, bear-22), same method.
- **Outcome:** straddle −21.6%; **call debit +23.4% (up +91% / down −100% → pure beta)**;
  put credit +3.7% (win 94%); **iron condor +10.0% (win 87%, worst −100%)**. Realized <
  implied **84%** (5.71 vs 3.55). Worst condor windows = 2020-02 (−100%), 2022-04 (−82%),
  2025-03 (−75%) — **all at LOW IV rank** (blowups arrive during calm).
- **Verdict:** ✅ **variance risk premium is real and robust across regimes**; call-debit
  exposed as beta, not edge; the −100% tail is structural and unwarned by IV rank.

### TC-11 — Cost-adjusted harness
- **Thesis:** transaction costs will haircut the seller's edge — maybe kill it.
- **Inputs:** TC-10 setup + $1/leg half-spread crossed on entry (SPX real ATM ≈ $1.5 → half $0.75).
- **Outcome:** iron condor **+10.0% → +7.6%** (win 86%); put credit +3.7% → +2.6%.
- **Verdict:** ✅ **edge survives realistic costs** (make-or-break test passed).

### TC-12 — Cost-sensitivity sweep
- **Thesis:** find the per-leg cost at which the edge vanishes.
- **Outcome:** condor mean by $/leg — $0 +10.0 · $1 +7.6 · $2 +5.2 · **$4 +0.9** · $6 −3.1.
  Put credit crosses 0 near ~$3.5/leg.
- **Verdict:** ✅ condor breakeven ≈ **$4.5/leg**, put credit ≈ $3.5; real SPX ≈ $1 →
  margin exists but is **thin and cost-sensitive** (wide OTM wings in stress erode it).

### TC-13 — Strike-distance sensitivity (1σ vs 1.5σ wings, $1/leg)
- **Thesis:** further-OTM wings are "safer."
- **Outcome:** W=1σ +7.6% (win 86%, worst −100%); **W=1.5σ +1.3% (win 93%, worst −56%)**.
- **Verdict:** ✅ tradeoff confirmed — further OTM cuts the tail but **kills the edge after
  costs**; the premium lives in the ~1σ zone.

### TC-14 — DTE sensitivity ($1/leg)
- **Thesis:** does days-to-expiry change the VRP harvest?
- **Outcome:** 14d +6.2% · 30d +7.6% · 45d +7.3% (all win ~86–91%, worst −100%).
- **Verdict:** ✅ DTE is a **minor lever**; 30–45d slightly best; tail persists at all DTE.

### TC-17 — Walk-forward / out-of-sample (iron condor, $1/leg)
- **Thesis:** if the VRP edge is period-fit, it will collapse out-of-sample.
- **Inputs:** TC-11 cost-adjusted condor, split into disjoint folds, in/out-of-sample,
  and per-year.
- **Outcome:** disjoint folds all positive — 2018–20 (incl COVID) **+6.7%**, 2021–23
  (incl bear) **+10.5%**, 2024–26 **+5.0%**. **In-sample 2018–21 +8.6% → out-of-sample
  2022–26 +6.6%** (both positive). **Positive mean in 100% of years (9/9)**, range
  +2.0% to +14.3%. But **every period carries a −59% to −100% worst window** (tail is
  ever-present, incl. calm years — 2024 −86%, 2025 −75%).
- **Verdict:** ✅ edge is **period-robust, not period-fit**. Now clears three
  independent hurdles: multi-regime (TC-10) + cost (TC-11) + out-of-sample (TC-17).
  Still modeled/skew-free prices; tail is structural. Remaining gate for "positive
  EV": real prices (TC-15).

---

## Planned / upcoming tests

- **TC-15 — Real historical option prices** (skew + true bid/ask). Replaces BS-at-VIX
  modeling; the biggest gap. Needs a data vendor (CBOE / ORATS). *Decisive for
  confirming the condor edge for real.*
- **TC-16 — Single-stock validation.** Limited by lack of historical single-stock IV /
  option data in yfinance; scope with a vendor.
- ~~**TC-17 — Walk-forward out-of-sample**~~ — **DONE** (see Details): edge is
  period-robust — positive in every year (9/9) and out-of-sample (+6.6%).
- **TC-18 — Surprise-vs-expected FOMC.** Fed-funds-futures consensus vs actual — the real
  directional driver we flagged as owed.
- **TC-19 — Managed exit vs held-to-expiry.** Close at 50% max profit / 21 DTE — does it
  cut the −100% tail while keeping most of the edge?
- **TC-20 — High-IV-rank-only selling** with an adequate sample (2018–26 had only ~7
  high-rank windows) — test whether selling only when IV is rich improves cost-adjusted return.
- **TC-21 — Open interest / volume as a directional or pinning signal (monthly OpEx).**
  Two competing, possibly contradictory retail heuristics, tested separately: **(a)
  "smart money" / unusual options activity** — strikes where volume >> existing OI
  (new opening flow, not closing) predict the direction of the underlying's next move;
  **(b) "max pain" / pin risk** — price gravitates by expiry toward the strike with the
  highest total OI (calls+puts), a mechanical dealer-hedging effect, not informed
  positioning. **Design:** leakage-free — signal computed from OI/volume snapshotted
  some days *before* each monthly (3rd-Friday) expiry, never same-day (same-day OI
  already reflects the gamma-pinning it would be "predicting"); multi-regime,
  multi-ticker (index + a range of liquid single names) like TC-10, since options flow
  reads differently across liquidity tiers (see TC-06's 0.3%–36.8% spread range);
  baseline to beat = "closest-to-spot strike" / no-signal.
  **Data check (2026-07-22) — confirmed via robin_stocks (RH's underlying API
  surface):** `get_option_historicals` returns OHLCV-style candles only
  (`begins_at/open_price/close_price/high_price/low_price/volume/session/
  interpolated`) — **no `open_interest` field**. This isn't an RH gap: OI is a
  static, once-daily OCC figure exposed only as a *live snapshot* on the
  quote/instrument endpoint (`get_option_quotes`); no broker exposes a backdated OI
  time series because the exchange itself doesn't publish one. **Splits the test:**
  **(a) the volume leg is buildable now** — real historical per-contract volume is
  available from RH, no vendor needed. **(b) the OI leg (and therefore "max pain,"
  which depends entirely on historical OI) stays blocked** — same gap as TC-15/16.
  Only fix: start logging our own daily OI snapshots going forward (can't backfill),
  or bring in a vendor (ORATS/CBOE). Given TC-04 (high POP ≠ good trade) and TC-08 (IV
  rank didn't predict the realized move), default posture is skeptical — this only
  earns a place in the framework if it clears the same three bars as the VRP finding:
  multi-regime (TC-10), cost-adjusted (TC-11), out-of-sample (TC-17).
  **Retrieval capability built (2026-07-23), hypothesis still untested.** A
  live chat tool (`get_options_board`, account-gated, see
  `trades-execution-design.md` §5) now surfaces the top 5 contracts by
  volume/OI for a ticker's nearest monthly expiration, filtered to OI>1000
  and volume>1000 — this satisfies the "smart money" leg's data-availability
  gap noted above (RH's `get_option_quotes` gives live volume + open
  interest directly, no vendor needed). **This is a data listing, not a
  validated signal** — TC-21's actual backtest (does high OI/volume predict
  direction or pin outcome, tested leakage-free across regimes) has not been
  run; the tool exists to look, not to imply the numbers predict anything
  yet.

## Standing conclusion (as of TC-14)
The one **real, multi-regime, cost-surviving** signal is the **variance risk premium**
harvested by **defined-risk short premium (iron condor, ~1σ, 30–45 DTE)**: implied > realized
in 84% of windows, ~+7.6% mean of capital-at-risk after $1/leg costs. It now clears
**three independent hurdles — multi-regime (TC-10), cost (TC-11), and out-of-sample /
every-year-positive (TC-17)**. **It is still not "positive EV"** — it rests on modeled
(skew-free) prices, carries a structural −100% tail that arrives during calm, and has a
thin cost margin. Status: *structurally reasonable, small-size candidate — the one
remaining gate is **real option prices with skew + true bid/ask (TC-15)**, which needs a
data vendor.* Directional structures (call debit) are **market beta, not edge**.
