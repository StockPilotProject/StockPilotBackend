# Evaluation Insights — Baseline (current one-shot evaluator)

Empirical look at the current `evaluation_agent` (Gemini, grounded in yfinance data only),
run against real holdings. Purpose: pinpoint exactly where the 5 knowledge pillars must
improve evaluations. Date: 2026-06-25. Model: gemini-2.5-flash.

## Scenarios run

| # | Context | Tickers | Result |
|---|---------|---------|--------|
| 1 | Fed "higher for longer", tech under pressure, mega-caps defensive | NVDA, PYPL, MSFT | **All Hold / medium** |
| 2 | NVIDIA **blowout earnings**, raised guidance, AI demand | NVDA | **Hold / medium** |
| 3 | Risk-on rally, crypto & high-beta speculatives surging | SNDL, QUBT, SHOP | **All Buy More / medium** |

## Observed failure modes

1. **Confidence is always "medium."** Across every evaluation, never `low`, never `high`.
   The model has no notion of calibrated confidence — it's a constant, not a signal.

2. **Stance echoes the user's framing rather than adding independent signal.**
   - Scenario 3: framed positively ("rallying hard") → **Buy More on all three** speculative
     names indiscriminately, no differentiation, no caution.
   - Scenario 1: framed defensively → Hold across the board.
   The evaluator largely mirrors the prompt's sentiment. **Risk: it amplifies the user's
   existing bias instead of grounding them** — the opposite of the cautious posture we want.

3. **No conviction even on a strong, clear catalyst.** Scenario 2 (blowout earnings + raised
   guidance — textbook bullish) still returned **Hold**, hedging on competition. It cannot
   commit when the evidence warrants it.

4. **One-shot, no memory.** Each evaluation is independent. No reference to prior calls on the
   same stock, no "last time this setup occurred, here's what happened."

5. **No falsifiable claim.** No horizon, no expected direction/magnitude, no price-at-eval —
   nothing that can later be checked against reality.

6. **No pattern/strategy lens.** No technical structure, no "this resembles pattern P."

7. **Per-stock isolation.** No portfolio-level or cross-stock consistency view.

## Mapping gaps → pillars (the fix)

| Observed gap | Pillar / mechanism that fixes it |
|---|---|
| Confidence stuck at "medium" | **Confidence model** — derive from convergence of independent evidence + calibration history, not the LLM's vibe |
| Echoes user framing / amplifies bias | **Fact Ledger** (independent observed facts) + **base-rate guardrail** + **Outcome Ledger** give an anchor independent of the prompt's sentiment |
| No conviction on strong catalyst | Corroboration across pillars + **Outcome Ledger** track record justify a confident Buy More / Sell |
| One-shot, no memory | **Fact Ledger** + **Derived Narrative** (recency-weighted history per stock) |
| No falsifiable claim | **Build step 1** — store stance + horizon + price-at-eval; seeds the **Outcome Ledger** |
| No pattern lens | **Strategy Library** + **Pattern Observations** |
| Per-stock isolation | Portfolio-level assembly in the evaluation step |

## Takeaways for the build

- The single biggest quality problem is **#2 (echoes framing / amplifies bias)** and
  **#1 (no real confidence)**. Both require an **independent evidence anchor** — exactly what
  the Fact + Outcome ledgers provide. This validates the planned build order.
- **Falsifiable claims (build step 1) are confirmed as the right first move** — without them
  we can never measure or fix #3 (conviction) or build the Outcome Ledger.
- The cautious-but-decisive voice we want is a *data* problem, not a prompt-tuning problem:
  caution should come from base rates and outcome history, conviction from corroboration.

Repro: `PYTHONPATH=. python3 scripts/eval_insight.py {1|2|3}`
