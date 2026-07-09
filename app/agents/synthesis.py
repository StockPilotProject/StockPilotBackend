"""
Synthesis node — the second LLM call. Takes the user's question and the context bundle
gathered by the tool-calling agent (the ToolMessages) and produces per-stock evaluations
grounded in that context. Also extracts structured detail (metrics, patterns, analyst
facts) from the raw tool outputs so the frontend can render a rich expanded view.
"""
import json
import re
import logging
from datetime import datetime
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
from app.graph.state import AgentState
from app.models.evaluation import StockEvaluation

logger = logging.getLogger(__name__)

SYNTH_PROMPT = """You are a stock evaluation analyst. Using ONLY the gathered context below and
the user's question, evaluate each focus stock.

Respond with ONLY a JSON array (no markdown), one object per focus stock:
[{"ticker": "...", "source": "...", "signal": "...", "reasoning": "...", "confidence": "medium"}]

confidence is exactly one of: low, medium, high

Rules:
- Return exactly ONE object for EACH focus stock listed below. Never return an empty array — if a
  focus stock has thin grounding, still evaluate it with whatever data is present and set
  confidence "low", explaining the limitation in reasoning.
- CRITICAL: tool outputs are prefixed with their own ticker (e.g. "P (Everpure, Inc.): ...").
  When writing the object for ticker X, use ONLY the tool outputs prefixed with X. Never pull in
  or reference a different company than the one you're currently writing about, even if it's more
  familiar to you or another focus stock's data is nearby in the context — an unfamiliar or
  thinly-covered ticker is NOT a cue to substitute a better-known company. If a ticker's tool
  outputs are genuinely thin or missing, say so at "low" confidence rather than filling the gap
  with anything not present in that ticker's own tool outputs.
- "signal" is a short neutral phrase describing the market picture, e.g. "consolidating near support",
  "strong momentum with analyst upgrades", "mixed signals — bullish chart, bearish fundamentals".
  Do NOT use "buy", "sell", "hold" language. Describe what is happening, not what to do.
- "reasoning" presents what analysts say, what the chart shows, and what yfinance data indicates.
  Present both bull and bear sides. Do NOT recommend a course of action — let the user decide.
- In "source", state what you grounded on, e.g. "analyst consensus + 3mo price action + video".
- Higher confidence only when multiple independent sources agree.
- You present data and context; you do not give financial advice or trading recommendations."""


def _extract_json_array(text: str) -> list:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    m = re.search(r"\[.*\]", text, re.DOTALL)
    return json.loads(m.group() if m else text)


# ── Detail extraction helpers ─────────────────────────────────────────────────

def _parse_market_data(text: str) -> dict | None:
    """Extract key metrics from get_market_data output text."""
    # Format: "NVDA (NVIDIA Corporation): price $194.83, P/E 45.2, 52w $47.0-$153.1, market cap $4.8T"
    m_price = re.search(r"price \$([0-9.]+)", text)
    m_pe = re.search(r"P/E ([0-9.]+)", text)
    m_52w = re.search(r"52w \$([0-9.]+)-\$([0-9.]+)", text)
    m_cap = re.search(r"market cap (\$[0-9.]+[TBMK])", text)
    m_name = re.search(r"\(([^)]+)\)", text)
    if not m_price:
        return None
    return {
        "price": m_price.group(1),
        "pe": m_pe.group(1) if m_pe else None,
        "week52_low": m_52w.group(1) if m_52w else None,
        "week52_high": m_52w.group(2) if m_52w else None,
        "market_cap": m_cap.group(1) if m_cap else None,
        "name": m_name.group(1) if m_name else None,
    }


def _parse_analyst_ratings(text: str) -> dict | None:
    """Extract Wall Street consensus from get_analyst_ratings output."""
    if "no analyst ratings" in text:
        return None
    m_rating = re.search(r"rating: (\S+)(?: \((\d+) analysts\))?", text)
    m_target = re.search(r"price target: mean \$([0-9.]+), high \$([0-9.]+), low \$([0-9.]+)", text)
    m_breakdown = re.search(
        r"breakdown: strongBuy (\d+), buy (\d+), hold (\d+), sell (\d+), strongSell (\d+)", text
    )
    changes = re.findall(r"(\d{4}-\d{2}-\d{2} .+?)(?:;|$)", text)
    return {
        "rating": m_rating.group(1) if m_rating else None,
        "analyst_count": m_rating.group(2) if m_rating and m_rating.group(2) else None,
        "target_mean": m_target.group(1) if m_target else None,
        "target_high": m_target.group(2) if m_target else None,
        "target_low": m_target.group(3) if m_target else None,
        "breakdown": {
            "strongBuy": int(m_breakdown.group(1)),
            "buy": int(m_breakdown.group(2)),
            "hold": int(m_breakdown.group(3)),
            "sell": int(m_breakdown.group(4)),
            "strongSell": int(m_breakdown.group(5)),
        } if m_breakdown else None,
        "recent_changes": [c.strip() for c in changes[:3]] if changes else [],
    }


def _parse_candle_patterns(text: str) -> list[dict]:
    """Extract detected patterns from identify_candle_patterns output."""
    # Output is JSON from the LLM — try to parse it
    m = re.search(r"\[.*\]", text, re.DOTALL)
    if not m:
        return []
    try:
        items = json.loads(m.group())
        patterns = []
        for item in items if isinstance(items, list) else []:
            patterns.append({
                "name": item.get("pattern") or item.get("name", ""),
                "date": item.get("date", ""),
                "signal": item.get("signal", ""),
                "interpretation": item.get("interpretation") or item.get("description", ""),
                "candles": item.get("candles", []),
            })
        return patterns
    except Exception:
        return []


def _parse_analyst_facts(text: str) -> list[dict]:
    """Extract per-analyst claims from get_analyst_facts output."""
    facts = []
    # Each line typically: "- AnalystHandle: claim text [bullish/bearish/neutral]"
    for line in text.splitlines():
        line = line.strip().lstrip("-• ").strip()
        if not line:
            continue
        m_type = re.search(r"\[(bullish|bearish|neutral)\]", line, re.IGNORECASE)
        claim_type = m_type.group(1).lower() if m_type else "neutral"
        claim = re.sub(r"\[.*?\]", "", line).strip()
        if claim:
            facts.append({"claim": claim, "claim_type": claim_type})
    return facts


def _extract_detail(ticker: str, tool_messages: list) -> dict:
    """Build structured detail for a ticker from all tool messages in the state."""
    ticker_upper = ticker.upper()
    detail: dict = {
        "metrics": None,
        "analyst_ratings": None,
        "patterns": [],
        "analyst_facts": [],
    }

    for msg in tool_messages:
        name = getattr(msg, "name", "") or ""
        content = msg.content or ""
        # Only process messages that mention this ticker
        if ticker_upper not in content.upper() and ticker_upper not in name.upper():
            continue

        if name == "get_market_data" and ticker_upper in content.upper():
            parsed = _parse_market_data(content)
            if parsed:
                detail["metrics"] = parsed

        elif name == "get_analyst_ratings" and ticker_upper in content.upper():
            parsed = _parse_analyst_ratings(content)
            if parsed:
                detail["analyst_ratings"] = parsed

        elif name == "identify_candle_patterns" and ticker_upper in content.upper():
            detail["patterns"] = _parse_candle_patterns(content)

        elif name in ("get_analyst_facts", "get_all_analyst_facts"):
            facts = _parse_analyst_facts(content)
            if facts:
                detail["analyst_facts"].extend(facts)

    return detail


# ── Main synthesis node ───────────────────────────────────────────────────────

def synthesis_node(state: AgentState, llm: BaseChatModel) -> dict:
    tool_messages = [m for m in state["messages"] if isinstance(m, ToolMessage)]

    context_chunks = [
        f"[{getattr(m, 'name', 'tool')}]\n{m.content}"
        for m in tool_messages
    ]
    bundle = "\n\n".join(context_chunks) or "(no tool data was gathered)"

    portfolio = state.get("portfolio")
    tickers = state.get("tickers_of_interest") or (portfolio.tickers() if portfolio else [])
    question = state["context"]

    human = (
        f"USER QUESTION:\n{question}\n\n"
        f"FOCUS STOCKS: {', '.join(tickers) or '(none specified)'}\n\n"
        f"GATHERED CONTEXT:\n{bundle}"
    )

    try:
        resp = llm.invoke([SystemMessage(content=SYNTH_PROMPT), HumanMessage(content=human)])
        data = _extract_json_array(resp.content)
    except Exception as e:
        logger.error("Synthesis failed: %s", e)
        return {"evaluations": []}

    evals = []
    for d in data if isinstance(data, list) else []:
        try:
            d["generated_at"] = datetime.utcnow()
            d["detail"] = _extract_detail(d.get("ticker", ""), tool_messages)
            evals.append(StockEvaluation(**d))
        except Exception as ex:
            logger.warning("Synthesis | skipped evaluation row: %s", ex)
            continue

    logger.info("Synthesis | produced %d evaluation(s)", len(evals))
    return {"evaluations": evals}
