"""
Intent router — classifies a chat message and extracts entities, using recent
conversation history for continuity. One cheap LLM call.

Returns: {intent, ticker, period, tickers}
  intent "chart"    -> render a candlestick chart (ticker + period)
  intent "evaluate" -> run portfolio evaluation (tickers = relevant subset)
  intent "other"    -> general/unsupported
"""
import json
import re
import logging
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage

logger = logging.getLogger(__name__)

VALID_PERIODS = {"1mo", "3mo", "6mo", "1y", "2y", "5y", "ytd", "max"}

ROUTER_PROMPT = """You are StockChat's request router. Classify the user's LATEST message
using the conversation so far, and extract entities.

Respond with ONLY valid JSON (no markdown):
{{
  "intent": "chart" | "evaluate" | "answer" | "other",
  "ticker": "<single stock ticker for a chart request, else null>",
  "period": "1mo" | "3mo" | "6mo" | "1y" | "2y" | "5y" | "ytd" | "max",
  "tickers": ["<portfolio tickers relevant to an evaluate request>"]
}}

Rules:
- A request to see a chart / candles / candlestick / price action / "how is X trading" => intent "chart".
- Resolve company names to ticker symbols (Apple->AAPL, Nvidia->NVDA, Microsoft->MSFT).
- Map timeframes to a period: "3 months"->"3mo", "last year"/"1 year"->"1y", "six months"->"6mo",
  "year to date"->"ytd". If no timeframe is given, use "6mo".
- IMPORTANT continuity: if the latest message lacks a ticker but the recent conversation was about
  a specific stock, infer that ticker (e.g. earlier about NVDA, now "show its 3 month chart" -> NVDA).
- Asking whether to hold/sell/buy, giving market context/news, OR simply asking about / sharing
  thoughts on a stock ("what about X", "thoughts on X", "how about X", "tell me about X") =>
  intent "evaluate". Set "tickers" to ONLY the specific stocks the user names or clearly refers to
  (resolve company names to tickers). Do NOT add tickers the user didn't mention. Use the full
  portfolio ONLY when the user explicitly asks about their whole portfolio ("my portfolio",
  "all my stocks", "everything").
- Informational / explanatory questions that want an explanation rather than a buy/sell/hold call
  ("summarize this video", "what did the analyst say", "what is a doji", "what's NVDA's P/E",
  "explain X") => intent "answer".
- Only greetings or clearly off-topic messages => intent "other".

The user's portfolio tickers: {portfolio}"""


def _extract_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    m = re.search(r"\{.*\}", text, re.DOTALL)
    return json.loads(m.group() if m else text)


def route(llm: BaseChatModel, message: str, history: list[dict], portfolio_tickers: list[str]) -> dict:
    convo = "\n".join(f"{h.get('role')}: {h.get('text')}" for h in history[-6:])
    try:
        resp = llm.invoke([
            SystemMessage(content=ROUTER_PROMPT.format(portfolio=", ".join(portfolio_tickers) or "(none)")),
            HumanMessage(content=f"Conversation so far:\n{convo or '(start)'}\n\nLatest message: {message}"),
        ])
        data = _extract_json(resp.content)
    except Exception as e:
        logger.error("Router failed, defaulting to evaluate: %s", e)
        return {"intent": "evaluate", "ticker": None, "period": "6mo", "tickers": portfolio_tickers}

    intent = data.get("intent") if data.get("intent") in ("chart", "evaluate", "answer", "other") else "answer"
    period = data.get("period") if data.get("period") in VALID_PERIODS else "6mo"
    ticker = data.get("ticker") or None
    if ticker:
        ticker = str(ticker).upper().strip()
    tickers = [str(t).upper() for t in (data.get("tickers") or [])]

    # Safety net: if it referenced specific stocks, evaluate them rather than punting to "other".
    if intent == "other" and tickers:
        intent = "evaluate"

    logger.info("Router | intent=%s ticker=%s period=%s tickers=%s", intent, ticker, period, tickers)
    return {"intent": intent, "ticker": ticker, "period": period, "tickers": tickers}
