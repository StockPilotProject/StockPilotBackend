import json
import re
import logging
from datetime import datetime
from typing import Optional
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage
from app.graph.state import AgentState
from app.models.evaluation import StockEvaluation
from app.models.market_data import MarketData

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a stock evaluation analyst. Given a user context and live market data for a stock, evaluate the stock.

Respond with ONLY valid JSON — no markdown, no code fences, no extra text. Use this exact schema:
{
  "ticker": "string",
  "source": "string (summarize where the context came from)",
  "signal": "string (one sentence describing the key signal from the context)",
  "stance": "Hold",
  "reasoning": "string (3-5 sentences: reference the live market data AND the user context to explain the stance)",
  "confidence": "medium"
}

stance must be exactly one of: Hold, Sell, Buy More
confidence must be exactly one of: low, medium, high

Rules:
- Use both the user context AND the market data to form your evaluation.
- Reference specific numbers from the market data (price, P/E, 52w range, headlines) in your reasoning.
- You are evaluating, not recommending. The user makes the final decision.
- Never guarantee future performance."""


def _build_market_context(md: MarketData) -> str:
    lines = [f"Stock: {md.name} ({md.ticker})"]
    if md.current_price:
        lines.append(f"Current Price: ${md.current_price:.2f}")
    if md.pe_ratio:
        lines.append(f"P/E Ratio: {md.pe_ratio:.2f}")
    if md.week_52_high and md.week_52_low:
        lines.append(f"52-Week Range: ${md.week_52_low:.2f} – ${md.week_52_high:.2f}")
    if md.market_cap:
        lines.append(f"Market Cap: ${md.market_cap / 1e9:.1f}B")
    if md.recent_headlines:
        lines.append("Recent Headlines:")
        for h in md.recent_headlines:
            lines.append(f"  - {h.title}" + (f" ({h.publisher})" if h.publisher else ""))
    return "\n".join(lines)


def _extract_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return json.loads(match.group())
    return json.loads(text)


def evaluation_agent_node(state: AgentState, llm: BaseChatModel) -> dict:
    """
    Evaluates each ticker using live market data + user context.
    """
    context = state["context"]
    tickers = state.get("tickers_of_interest", [])
    market_data_list: list[MarketData] = state.get("market_data", [])
    existing = list(state.get("evaluations", []))

    market_data_map = {md.ticker: md for md in market_data_list}

    for ticker in tickers:
        md = market_data_map.get(ticker)
        market_section = _build_market_context(md) if md else f"Stock: {ticker}\n(No market data available)"

        try:
            response = llm.invoke([
                SystemMessage(content=SYSTEM_PROMPT),
                HumanMessage(content=(
                    f"USER CONTEXT:\n{context}\n\n"
                    f"LIVE MARKET DATA:\n{market_section}"
                )),
            ])
            data = _extract_json(response.content)
            data["generated_at"] = datetime.utcnow()
            data["ticker"] = ticker
            existing.append(StockEvaluation(**data))
        except Exception as e:
            logger.error("Evaluation failed for %s: %s", ticker, e)
            continue

    return {"evaluations": existing}
