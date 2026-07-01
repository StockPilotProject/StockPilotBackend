"""
Ingest agent — classifies a YouTube video transcript and extracts:
  - Facts: specific claims about named stocks (bullish/bearish/neutral)
  - Strategies: reusable trading frameworks or patterns the analyst teaches

Facts go to fact_ledger. Strategies go to strategies table (with analyst attribution).
"""
import json
import logging
import re
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage

logger = logging.getLogger(__name__)

INGEST_PROMPT = """You are a financial content classifier. You will be given a YouTube video
transcript from a stock analyst. Extract two types of content:

1. FACTS — specific claims the analyst makes about named stocks. A fact must:
   - Name a specific stock ticker or company (e.g. "Nvidia", "AAPL")
   - Express a view (bullish, bearish, or neutral)
   - Be a concrete claim or observation, not generic commentary

2. STRATEGIES — reusable trading frameworks, patterns, or methodologies the analyst teaches.
   A strategy must be a generalizable concept (e.g. "how to trade a Hammer candle near support")
   NOT a one-time stock-specific opinion.

Respond with ONLY a JSON object (no markdown):
{
  "facts": [
    {
      "ticker": "NVDA",
      "claim": "Analyst expects NVDA to reach $200 by end of Q3 based on AI data center demand",
      "claim_type": "bullish"
    }
  ],
  "strategies": [
    {
      "name": "Volume Confirmation for Engulfing Patterns",
      "description": "Analyst teaches that a Bullish Engulfing pattern is only reliable when accompanied by volume 2x the 20-day average",
      "signal": "bullish",
      "pattern_type": "continuation",
      "stance_hint": "consider_buy",
      "reliability": "high"
    }
  ]
}

claim_type is one of: bullish, bearish, neutral
signal is one of: bullish, bearish, neutral
pattern_type is one of: reversal, continuation, indecision
stance_hint is one of: consider_buy, consider_sell, hold, watch
reliability is one of: low, medium, high

Return empty arrays if nothing qualifies. Be conservative — only extract clear, specific content."""


def _extract_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    m = re.search(r"\{.*\}", text, re.DOTALL)
    return json.loads(m.group() if m else text)


def classify_transcript(
    llm: BaseChatModel,
    transcript: str,
    video_title: str = "",
    max_chars: int = 12000,
) -> dict:
    """
    Classify a video transcript and return extracted facts and strategies.
    Returns: {"facts": [...], "strategies": [...]}
    """
    content = f"Video title: {video_title}\n\nTranscript:\n{transcript[:max_chars]}"
    try:
        resp = llm.invoke([
            SystemMessage(content=INGEST_PROMPT),
            HumanMessage(content=content),
        ])
        data = _extract_json(resp.content)
        facts = data.get("facts") or []
        strategies = data.get("strategies") or []
        logger.info(
            "ingest_agent | '%s' → %d fact(s), %d strategy/ies",
            video_title[:60], len(facts), len(strategies),
        )
        return {"facts": facts, "strategies": strategies}
    except Exception as e:
        logger.error("ingest_agent | classify failed: %s", e)
        return {"facts": [], "strategies": []}
