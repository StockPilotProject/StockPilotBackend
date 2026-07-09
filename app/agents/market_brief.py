"""
Market brief agent — structured (not prose) response for market-wide questions like
"why is the market red today" or "what are the top stocks today". Unlike answer_agent,
this always fetches the same shape of data up front (indexes, news, movers, then a
single LLM pass to extract callouts + check for recent earnings on mentioned tickers)
so the frontend can render a compact card with an in-place "More Details" expansion —
no follow-up API call needed when the user clicks it.
"""
import json
import re
import logging
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage
from app.tools.registry import fetch_index_data, fetch_market_news, fetch_market_movers, fetch_earnings_report

logger = logging.getLogger(__name__)

_LOSER_WORDS = ("loser", "losing", "down big", "worst", "biggest drop", "crashing", "falling")
_ACTIVE_WORDS = ("most active", "most-active", "highest volume", "trading volume")

_CALLOUT_PROMPT = """Given this market news, do two things and respond with ONLY valid JSON:

1. "callouts": 3-5 short, factual one-line bullets summarizing the most notable specific
   points (numbers, events, named companies) — not a restatement of every headline, just
   what's actually notable. No buy/sell language.
2. "tickers": stock ticker symbols for any company explicitly named in the news that has
   a public US ticker (e.g. "Nvidia" -> "NVDA", "HCA Healthcare" -> "HCA"). Max 5. Empty
   list if none are clearly identifiable.

{{"callouts": ["...", "..."], "tickers": ["...", "..."]}}

News:
{news}"""


def _movers_category(message: str) -> str:
    lower = message.lower()
    if any(w in lower for w in _LOSER_WORDS):
        return "day_losers"
    if any(w in lower for w in _ACTIVE_WORDS):
        return "most_actives"
    return "day_gainers"


def _extract_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    m = re.search(r"\{.*\}", text, re.DOTALL)
    return json.loads(m.group() if m else text)


def run_market_brief(llm: BaseChatModel, message: str) -> dict:
    """Returns {indexes, news, movers, key_callouts, earnings} — always all fields
    populated (earnings may be an empty list if nothing recent), for in-place expansion
    on the frontend rather than a second round-trip."""
    indexes = fetch_index_data()
    news = fetch_market_news(8)
    movers = fetch_market_movers(_movers_category(message), count=8)

    callouts: list[str] = []
    earnings: list[dict] = []
    if news:
        news_text = "\n".join(f"- {n['title']}: {n['summary']}" for n in news)
        try:
            resp = llm.invoke([
                SystemMessage(content=_CALLOUT_PROMPT.format(news=news_text)),
                HumanMessage(content="Extract now."),
            ])
            data = _extract_json(resp.content)
            callouts = [str(c) for c in (data.get("callouts") or [])][:5]
            tickers = [str(t).upper() for t in (data.get("tickers") or [])][:5]
            for t in tickers:
                report = fetch_earnings_report(t)
                if report:
                    earnings.append(report)
        except Exception as e:
            logger.warning("market_brief | callout extraction failed: %s", e)

    return {
        "indexes": indexes,
        "news": news,
        "movers": movers,
        "key_callouts": callouts,
        "earnings": earnings,
    }
