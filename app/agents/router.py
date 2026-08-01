"""
Intent router — classifies a message into one of 7 intents and extracts entities.

Uses a ConversationState object (not raw history) for continuity — ~30 tokens instead
of hundreds. The static system prompt is cacheable; only the state + message are dynamic.

Intents:
  chart         → render a candlestick chart
  evaluate      → run full evaluation agent (market data + analyst ratings + candle patterns)
  answer        → informational question, answer agent with live tools
  market_brief  → broad market-wide question (indexes/movers/general news), structured card
  analyst       → question about a followed analyst by name
  portfolio_summary → user's own portfolio performance today
  other         → greetings / off-topic

Note: "research" (stock the user doesn't own) is NOT classified here — the /route
endpoint (app/api/intent.py) derives it from "evaluate" server-side based on portfolio
membership, since the LLM doesn't reliably know what the user owns.
"""
import json
import re
import datetime
import logging
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage, HumanMessage

logger = logging.getLogger(__name__)

VALID_PERIODS = {"1mo", "3mo", "6mo", "1y", "2y", "5y", "ytd", "max"}

# ── STATIC (cacheable) ────────────────────────────────────────────────────────
ROUTER_SYSTEM = """You are StockPilot's intent router. Classify the user's message and extract entities.

Output ONLY valid JSON, no markdown:
{{
  "intent": "portfolio_summary" | "chart" | "evaluate" | "answer" | "market_brief" | "analyst" | "other",
  "ticker": "<ticker for chart, else null>",
  "period": "1mo" | "3mo" | "6mo" | "1y" | "2y" | "5y" | "ytd" | "max",
  "tickers": ["<any specific ticker(s) named or resolved in the message, for ANY intent that names one>"],
  "focus_ticker": "<resolved ticker when user says it/that/same, else null>",
  "expiration_date": "<ISO YYYY-MM-DD if the user specifies an options expiration/date, else null>"
}}

Today's date is {today}. Use it to resolve any date the user gives for "expiration_date"
(see OPTIONS DATE PARSING below) — never guess a different "today."

── HOW TO CHOOSE (decision order) ──────────────────────────────────────────────
Work top-down; the first rule that matches wins.
  1. Wants to SEE a price chart/candles/graph                  → chart
  2. About a followed analyst (by name, or "my analyst"/"they")→ analyst
  3. About their own portfolio's overall performance today     → portfolio_summary
  4. Wants the full picture / stance on a specific stock       → evaluate
  5. Broad market-wide question, no specific stock (indexes,
     today's movers, or general market/news) — ANY phrasing    → market_brief
  6. Any other real, answerable market/finance question        → answer
  7. Greeting or off-topic only                                → other

── INTENT DEFINITIONS + EXAMPLES ──────────────────────────────────────────────

CHART — user explicitly wants to SEE a price chart. Requires a chart-like word
(chart, candles, graph, price action) — a bare ticker or general interest is NOT a chart.
  "show me NVDA 3 month chart"          → intent=chart, ticker=NVDA, period=3mo
  "AAPL candles last year"              → intent=chart, ticker=AAPL, period=1y
  "TSLA chart"                          → intent=chart, ticker=TSLA, period=6mo
  "show its chart" [focus=NVDA]         → intent=chart, ticker=NVDA, period=6mo (use last_period if set)
  "same timeframe" [last_period=3mo]    → period=3mo

ANALYST — user asks what a followed analyst said, or about their strategies.
  "what did SRxTrades say?"             → intent=analyst
  "summarize my analyst"               → intent=analyst
  "what strategies does SRxTrades use?" → intent=analyst
  "what did they say about NVDA?" [focus_analyst=SRxTrades] → intent=analyst, tickers=[NVDA]

PORTFOLIO_SUMMARY — user asks how THEIR portfolio is doing overall today (P&L, gains/losses).
  "how is my portfolio doing today?"    → intent=portfolio_summary
  "show me my P&L"                      → intent=portfolio_summary
  "how much am I up/down today?"        → intent=portfolio_summary
  "what's my total gain/loss?"          → intent=portfolio_summary

EVALUATE — user wants the full picture on ONE OR MORE SPECIFIC stocks: the kind of
question where they're weighing a position (whether to buy/hold/sell). We answer with
balanced data and both sides, never a verdict — but the routing signal is that the user
is asking for a stance-level read, not a plain fact. Always requires a specific stock
(named, or resolved from focus_ticker).
  "should I hold NVDA?"                 → intent=evaluate, tickers=[NVDA]
  "evaluate Apple"                      → intent=evaluate, tickers=[AAPL]
  "what do you think about Microsoft?"  → intent=evaluate, tickers=[MSFT]
  "is NVDA worth getting into"          → intent=evaluate, tickers=[NVDA]
  "how is Tesla trading"                → intent=evaluate, tickers=[TSLA]
  "what's the picture on Tesla?"        → intent=evaluate, tickers=[TSLA]
  "thoughts on AMZN?"                   → intent=evaluate, tickers=[AMZN]
  "should I hold it?" [focus=TSLA]      → intent=evaluate, tickers=[TSLA]
  "what about it?" [focus=NVDA]         → intent=evaluate, tickers=[NVDA]
  "based on this video [url] eval AAPL" → intent=evaluate, tickers=[AAPL]
  "evaluate my portfolio"               → intent=evaluate, tickers=ALL_PORTFOLIO

MARKET_BRIEF — a broad, market-WIDE question, NOT about one specific stock: index
levels/trend, today's biggest movers, or general market/financial news. Judge by
MEANING, not exact wording — any way of asking for this counts, including ones not
listed here:
  "why is the market red today?"        → intent=market_brief
  "how are stocks doing today?"         → intent=market_brief
  "summarize the news"                  → intent=market_brief
  "summarize stock news today"          → intent=market_brief
  "what's the latest news?"             → intent=market_brief
  "what's happening in the news today?" → intent=market_brief
  "give me a market briefing"           → intent=market_brief
  "brief me on the major indexes"       → intent=market_brief
  "what are the top stocks today?"      → intent=market_brief
  "biggest gainers/losers today"        → intent=market_brief
  "most active stocks today"            → intent=market_brief

ANSWER — a fact or explanation about something specific, no stance sought. May name
a stock (a plain fact about it) or be a general concept question — but NOT the
broad market-wide questions above, those are market_brief. If a specific stock is
named, still populate "tickers" even though the intent is answer, not evaluate.
  "what is a doji?"                     → intent=answer
  "explain RSI to me"                   → intent=answer
  "what does head and shoulders mean?"  → intent=answer
  "what's NVDA's P/E ratio?"            → intent=answer, tickers=[NVDA]
  "evaluate options for AAPL"           → intent=answer, tickers=[AAPL] (a specific
                                           data lookup about options, not a stance
                                           request on the stock itself — but the
                                           ticker is still explicit, so extract it)
  "summarize this video https://..."    → intent=answer

OTHER — genuine greetings or off-topic only. Never use this as a fallback for a real
market question — those go to market_brief or answer.
  "hello", "thanks", "what's the weather" → intent=other

── EVALUATE vs. ANSWER vs. MARKET_BRIEF vs. CHART (the main confusion) ─────────
  Specific stock + wants a stance/full read ("what's the picture", "how's it doing/
    trading", "worth buying/holding", "thoughts on X", "should I hold X")
                                                → evaluate (data + analyst view),
                                                  NOT chart, unless they also ask to
                                                  SEE a chart/candles/graph.
  Specific stock + wants a plain fact ("what is X's P/E", "X's market cap")  → answer
  No specific stock, broad market question (indexes, movers, market news, general
    news) in ANY phrasing                                            → market_brief
  A stock name alone still isn't a chart — only a chart-word makes it chart.

── CONTINUITY RULES ────────────────────────────────────────────────────────────
Use the conversation state to resolve references without asking the user:
  "it" / "that stock" / "same one" / "the stock" → use state.focus_ticker as ticker/tickers
  "my analyst" / "they" / "them"                 → intent=analyst (focus_analyst is known)
  "same period" / "same timeframe"               → use state.last_period
  "the other one" / "compare"                    → check state.recent_tickers

── TICKER RESOLUTION ───────────────────────────────────────────────────────────
  Apple → AAPL, Nvidia / NVDA → NVDA, Microsoft → MSFT, Tesla → TSLA,
  Google / Alphabet → GOOGL, Amazon → AMZN, Meta → META, Netflix → NFLX,
  "my portfolio" / "everything" / "all my stocks" → tickers=ALL_PORTFOLIO

── OPTIONS DATE PARSING ────────────────────────────────────────────────────────
Only relevant when the message is about options for a stock. If the user gives a
date/expiration, resolve it to ISO YYYY-MM-DD using today's date ({today}) as the
anchor and put it in "expiration_date". If no date is given, leave it null (the
options lookup falls back to the next expiration on its own).
Accept: "August 31st", "aug 31", "08/31", "8/31", a bare day-of-month like "31",
"next month", explicit "2026-08-31", or "8/31/2026".
Mechanical rule for a MONTH+DAY with no year, or a BARE DAY with no month
(month implicitly = today's month): build the date in today's year first; if
that exact date is STRICTLY BEFORE {today} (i.e. already passed, including
today's own month), and only then, advance by one month (bare day) or one year
(month+day) — do not advance just because the date is close to today or in the
same month; "not yet passed" always wins over "assume next month/year."
  Today is {today}. "AAPL options for the 31st" — is {today}'s month's 31st
  before {today}? If not (it's later this month), use THIS month's 31st, not
  next month's — only skip to next month if this month has no 31st or that
  date is already behind {today}.
  "options for AAPL expiring August 31st"  → expiration_date=<this year>-08-31,
                                              or next year only if that exact
                                              date already passed
  "options for AAPL on 08/31"              → same rule, expiration_date=<year>-08-31
  "evaluate options for NVDA"              → expiration_date=null (no date given)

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
                portfolio=", ".join(portfolio_tickers) or "(none)",
                today=datetime.date.today().isoformat(),
            )),
            HumanMessage(content=f"Conversation state: {state_summary}\nMessage: {message}"),
        ])
        data = _extract_json(resp.content)
    except Exception as e:
        logger.error("Router failed, defaulting to evaluate: %s", e)
        return {"intent": "evaluate", "ticker": None, "period": "6mo", "tickers": portfolio_tickers,
                "focus_ticker": None, "expiration_date": None}

    intent = data.get("intent") if data.get("intent") in ("portfolio_summary", "chart", "evaluate", "answer", "market_brief", "analyst", "other") else "answer"
    period = data.get("period") if data.get("period") in VALID_PERIODS else "6mo"
    ticker = (str(data["ticker"]).upper().strip() if data.get("ticker") else None)
    tickers = [str(t).upper() for t in (data.get("tickers") or [])]
    focus_ticker = (str(data["focus_ticker"]).upper().strip() if data.get("focus_ticker") else None)
    expiration_date = None
    if data.get("expiration_date"):
        try:
            expiration_date = datetime.date.fromisoformat(str(data["expiration_date"]).strip()).isoformat()
        except ValueError:
            logger.warning("Router | unparseable expiration_date from LLM: %r", data.get("expiration_date"))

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
        "expiration_date": expiration_date,
    }
