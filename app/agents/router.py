"""
Intent router — classifies a message into one of 5 intents and extracts entities.

Uses a ConversationState object (not raw history) for continuity — ~30 tokens instead
of hundreds. The static system prompt is cacheable; only the state + message are dynamic.

Intents:
  chart    → render a candlestick chart
  evaluate → run full evaluation agent (market data + analyst ratings + candle patterns)
  answer   → informational question, answer agent with live tools
  analyst  → question about a followed analyst by name
  other    → greetings / off-topic
"""
import json
import re
import logging
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage

logger = logging.getLogger(__name__)

VALID_PERIODS = {"1mo", "3mo", "6mo", "1y", "2y", "5y", "ytd", "max"}

# ── STATIC (cacheable) ────────────────────────────────────────────────────────
ROUTER_SYSTEM = """You are StockPilot's intent router. Classify the user's message and extract entities.

Output ONLY valid JSON, no markdown:
{{
  "intent": "portfolio_summary" | "chart" | "evaluate" | "answer" | "analyst" | "other",
  "ticker": "<ticker for chart, else null>",
  "period": "1mo" | "3mo" | "6mo" | "1y" | "2y" | "5y" | "ytd" | "max",
  "tickers": ["<tickers for evaluate>"],
  "focus_ticker": "<resolved ticker when user says it/that/same, else null>"
}}

── INTENT DEFINITIONS + EXAMPLES ──────────────────────────────────────────────

PORTFOLIO_SUMMARY — user asks how their portfolio is doing overall today (P&L, gains/losses).
  "how is my portfolio doing today?"    → intent=portfolio_summary
  "show me my P&L"                      → intent=portfolio_summary
  "how much am I up/down today?"        → intent=portfolio_summary
  "what's my total gain/loss?"          → intent=portfolio_summary
  "portfolio performance"               → intent=portfolio_summary

CHART — user explicitly wants to SEE a price chart/candles. Only classify as chart when the
message names a chart-like artifact (chart, candles, graph, price action) — not just a ticker
or general interest in a stock.
  "show me NVDA 3 month chart"          → intent=chart, ticker=NVDA, period=3mo
  "AAPL candles last year"              → intent=chart, ticker=AAPL, period=1y
  "show its chart" [focus=NVDA]         → intent=chart, ticker=NVDA, period=6mo (use last_period if set)
  "same timeframe" [last_period=3mo]    → period=3mo
  "TSLA chart"                          → intent=chart, ticker=TSLA, period=6mo

EVALUATE — user wants a buy/hold/sell stance. Run the full evaluation agent.
  "should I hold NVDA?"                 → intent=evaluate, tickers=[NVDA]
  "evaluate Apple"                      → intent=evaluate, tickers=[AAPL]
  "what do you think about Microsoft?"  → intent=evaluate, tickers=[MSFT]
  "should I hold it?" [focus=TSLA]      → intent=evaluate, tickers=[TSLA]
  "evaluate my portfolio"               → intent=evaluate, tickers=ALL_PORTFOLIO
  "based on this video [url] eval AAPL" → intent=evaluate, tickers=[AAPL]
  "what about it?" [focus=NVDA]         → intent=evaluate, tickers=[NVDA]
  "I'm thinking of buying Tesla — what's the picture?" → intent=evaluate, tickers=[TSLA]
  "how is Tesla trading"                → intent=evaluate, tickers=[TSLA] (wants the full picture, not just a chart)
  "is NVDA worth getting into"          → intent=evaluate, tickers=[NVDA]

ANSWER — user wants information or explanation, no buy/sell stance needed.
  "what is a doji?"                     → intent=answer
  "what's NVDA's P/E ratio?"            → intent=answer
  "summarize this video https://..."    → intent=answer
  "explain RSI to me"                   → intent=answer
  "what does head and shoulders mean?"  → intent=answer

ANALYST — user asks about a followed analyst by name or says "my analyst".
  "what did SRxTrades say?"             → intent=analyst
  "summarize my analyst"                → intent=analyst
  "what strategies does SRxTrades use?" → intent=analyst
  "what did they say about NVDA?" [focus_analyst=SRxTrades] → intent=analyst, tickers=[NVDA]

OTHER — greetings, off-topic only.
  "hello", "thanks", "what's the weather" → intent=other

── CONTINUITY RULES ────────────────────────────────────────────────────────────
Use the conversation state to resolve references without asking the user:
  "it" / "that stock" / "same one" / "the stock" → use state.focus_ticker as ticker/tickers
  "my analyst" / "they" / "them"                 → intent=analyst (focus_analyst is known)
  "same period" / "same timeframe"               → use state.last_period
  "the other one" / "compare"                    → check state.recent_tickers

── TIE-BREAKERS ────────────────────────────────────────────────────────────────
  Question has a URL + "evaluate" → evaluate (not answer)
  "what about X?" → evaluate (opinion/stance wanted)
  "what is X's P/E?" → answer (fact wanted, no stance)
  User says "my portfolio" / "everything" / "all my stocks" → evaluate, tickers=ALL_PORTFOLIO
  Analyst name mentioned + asking what they said → analyst (not answer)
  Ambiguous with no stock mentioned and no focus_ticker → other
  "what's the picture", "how's it doing/trading", "worth buying/holding", "thoughts on X"
    → evaluate (wants the full picture: data + analyst view), NOT chart, unless the
    message also explicitly asks to see/show a chart/candles/graph

── TICKER RESOLUTION ───────────────────────────────────────────────────────────
  Apple → AAPL, Nvidia / NVDA → NVDA, Microsoft → MSFT, Tesla → TSLA,
  Google / Alphabet → GOOGL, Amazon → AMZN, Meta → META, Netflix → NFLX

Portfolio tickers (use ALL of these when user says "my portfolio"): {portfolio}"""


def _extract_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    m = re.search(r"\{.*\}", text, re.DOTALL)
    return json.loads(m.group() if m else text)


def route(
    llm: BaseChatModel,
    message: str,
    state: dict,
    portfolio_tickers: list[str],
) -> dict:
    """
    Classify a message and extract entities.

    state: ConversationState dict from the frontend:
      { focus_ticker, focus_analyst, last_intent, last_period,
        recent_tickers, last_youtube_url }
    """
    state_summary = (
        f"focus_ticker={state.get('focus_ticker') or 'none'}, "
        f"focus_analyst={state.get('focus_analyst') or 'none'}, "
        f"last_intent={state.get('last_intent') or 'none'}, "
        f"last_period={state.get('last_period') or '6mo'}, "
        f"recent_tickers={state.get('recent_tickers') or []}"
    )

    try:
        resp = llm.invoke([
            SystemMessage(content=ROUTER_SYSTEM.format(
                portfolio=", ".join(portfolio_tickers) or "(none)"
            )),
            HumanMessage(content=f"Conversation state: {state_summary}\nMessage: {message}"),
        ])
        data = _extract_json(resp.content)
    except Exception as e:
        logger.error("Router failed, defaulting to evaluate: %s", e)
        return {"intent": "evaluate", "ticker": None, "period": "6mo", "tickers": portfolio_tickers}

    intent = data.get("intent") if data.get("intent") in ("portfolio_summary", "chart", "evaluate", "answer", "analyst", "other") else "answer"
    period = data.get("period") if data.get("period") in VALID_PERIODS else "6mo"
    ticker = (str(data["ticker"]).upper().strip() if data.get("ticker") else None)
    tickers = [str(t).upper() for t in (data.get("tickers") or [])]
    focus_ticker = (str(data["focus_ticker"]).upper().strip() if data.get("focus_ticker") else None)

    # Safety: if "other" but stocks were mentioned, treat as evaluate
    if intent == "other" and (ticker or tickers):
        intent = "evaluate"

    # Safety: if evaluate with no tickers but we have a focus_ticker, use it
    if intent == "evaluate" and not tickers and state.get("focus_ticker"):
        tickers = [state["focus_ticker"]]

    logger.info(
        "Router | intent=%s ticker=%s period=%s tickers=%s focus=%s",
        intent, ticker, period, tickers, focus_ticker,
    )
    return {
        "intent": intent,
        "ticker": ticker,
        "period": period,
        "tickers": tickers,
        "focus_ticker": focus_ticker,
    }
