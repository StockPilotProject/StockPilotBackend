# FOMC Options / IV-Crush Study — SPX

**Question:** Around Fed decisions, does buying options pay? Specifically, is the
"predict the decision-day candle → buy a PUT or CALL" idea profitable once you
account for implied volatility (IV crush), theta, and the premium you pay?

**Method:** SPX (`^GSPC`) + the VIX family as the IV proxy (VIX *is* SPX implied
vol). VIX9D (9-day IV, since 2011) and VIX1D (1-day IV, since 2023-04) proxy the
short-dated contracts a Fed-day trade actually uses. Option P&L modeled with
Black-Scholes across each FOMC decision (2016–2026, 83–84 meetings; 26 in the
VIX1D era). Buy at T-1 close, hold across the 2pm announcement.

---

## Findings

### 1. IV crush is real but modest at the index level
IV (day-before → day-after, event digested):
- **VIX9D: median −5.2%, fell 65% of meetings** (mean −2.5%)
- **VIX1D: median −2.4%, fell 58%** (mean −0.4%)

Real, but single-digit at the index level. NOTE: VIX9D/VIX1D are constant-maturity
indices that roll daily — an individual weekly contract's crush is **more violent**
than this. So these numbers *understate* the crush a specific option suffers.

### 2. Long straddles bleed — worse the longer-dated
Buy ATM straddle, hold over the announcement:
- **9-day straddle: median −5.5%, wins only 27%** (2016–2026). Classic bleed:
  you pay for 9 days of vol, the event resolves, IV + theta decay, and the 1-day
  move rarely covers the premium. Loses ~3 of every 4 meetings.
- **0–1DTE straddle: median −1.5%, wins 50%, mean +10.6%** (2023+). The pure
  day-of straddle is closer to a coin flip with positive skew — the mean is
  dragged up by a couple of big-move meetings (Mar & Jun 2026, ~−1.3% days).

### 3. Single-leg PUT/CALL — the worst structure (this is the original idea)
0–1DTE directional bet, must call the side right:
- **Long CALL: median −100% (expires worthless 62% of meetings), wins 31%**
- **Long PUT: median −94% (worthless 38%), wins 27%**, mean +25% — but that
  positive mean is **entirely two outlier meetings**; the typical outcome is a
  near-total loss of premium.

Buying a single 0DTE option into the Fed loses most or all of the premium on the
**majority** of meetings. You have to be right on **direction AND magnitude AND**
beat an event-inflated premium — three coin flips stacked.

### 4. The market prices Fed-day vol about right
Short-dated implied breakeven move **0.68%** vs realized **0.73%**; realized
exceeded implied on **50%** of meetings. There is **no systematic index-level
mispricing** to harvest in either direction in this sample.

---

## Conclusion (what this means for the feature)

1. **The literal ask — "predict the candle, buy a PUT or CALL" — has the worst
   expectancy of any structure tested.** Single-leg 0DTE directional bets into
   the Fed expire worthless 40–60% of the time and win ~30%. The earlier candle
   research already showed no reliable day-of *direction*; this shows that even
   *with* direction, the premium + crush usually eats the trade. **Do not build
   a bot that auto-buys single-leg directional options on a candle prediction.**

2. **IV crush hurts long premium most on longer-dated structures** — if long
   options are used at all, they should be as short-dated as possible and sized
   as pure lottery tickets, not a core strategy.

3. **Implied ≈ realized means there's no free lunch either way.** Premium-SELLING
   (harvesting the crush + theta on the ~65% of meetings that are non-events) is
   the structure the payoff data favors, BUT the implied≈realized result means
   it's roughly break-even before costs too, and it carries tail risk on the rare
   big-move meeting. If pursued, it must be **defined-risk** (credit spreads /
   iron condors), never naked short options — which aligns with the guardrails in
   the trades design doc (§6).

4. **Net:** the Fed-decision options edge is weak-to-nonexistent at the index
   level. The feature's value is not "SP predicts the Fed and prints money" — it's
   a disciplined, defined-risk, propose-and-confirm executor that avoids the
   negative-expectancy trades (single-leg 0DTE lottery buys) a human is tempted
   into. Frame it as risk control, not alpha.

> **Scope of this evidence (do not over-extend):** this study is evidence
> *against* naive FOMC long-premium buying — it is **not** validation that credit
> spreads, iron condors, or any stock-specific strategy has positive expectancy.
> Given VIX-family proxies, Black–Scholes, no bid/ask, and n=26 in the VIX1D era,
> **nothing in the Strategy Library is validated by it.** Every structure remains an
> unproven hypothesis until calibrated out-of-sample.

---

## Limitations
- VIX-family are constant-maturity proxies; real contract IV is more event-loaded
  and crushes harder → long-premium results here are *optimistic*.
- **Transaction costs / bid-ask not modeled.** SPX 0DTE spreads are wide;
  including them makes every *buying* result worse and every *selling* result
  thinner.
- Small samples in the short-dated era (n=26); fat tails mean a few meetings
  dominate the means. Directional means (esp. long-put +25%) are outlier-driven,
  not a stable edge.
- Index-level only. Does not model surprise-vs-expected (a hike that was priced
  in ≠ a surprise hold), which is the real driver and would need Fed-funds-futures
  expectations data.

_Scripts: `scratchpad/iv_crush2.py` (reproduce). Data: yfinance ^GSPC/^VIX9D/^VIX1D._
