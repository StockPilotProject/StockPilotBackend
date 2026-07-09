"""
Tool registry for the context-gathering agent. Each tool returns a compact
text snippet (kept small to control tokens) that becomes part of the context
bundle the synthesis step reasons over.

Adding a new capability = adding a @tool here and listing it in TOOLS.
"""
import logging
import yfinance as yf
from langchain_core.tools import tool
from app.tools.youtube import get_transcript
from app.config import LLM
from app.tools.candle_patterns import identify_patterns

logger = logging.getLogger(__name__)

_VALID_PERIODS = {"1mo", "3mo", "6mo", "1y", "2y", "5y"}


@tool
def get_market_data(ticker: str) -> str:
    """Live fundamentals for a stock ticker: current price, P/E ratio, 52-week range,
    and market cap. Use for current valuation and basic fundamentals."""
    try:
        info = yf.Ticker(ticker).info
    except Exception as e:
        return f"{ticker}: market data error: {e}"
    price = info.get("currentPrice") or info.get("regularMarketPrice")
    if not price:
        return f"{ticker}: no market data (invalid ticker?)"
    pe = info.get("trailingPE")
    lo, hi = info.get("fiftyTwoWeekLow"), info.get("fiftyTwoWeekHigh")
    cap = info.get("marketCap")
    cap_str = f"${cap/1e9:.1f}B" if cap else "n/a"
    return (f"{ticker} ({info.get('shortName','')}): price ${price}, "
            f"P/E {pe if pe else 'n/a'}, 52w ${lo}-${hi}, market cap {cap_str}")


@tool
def get_candles(ticker: str, period: str = "3mo") -> str:
    """Recent price action / candlestick summary for a ticker over a period
    (1mo, 3mo, 6mo, 1y). Use for technical or chart analysis: trend, momentum,
    recent highs/lows. Call this when an analyst discusses chart patterns or levels."""
    period = period if period in _VALID_PERIODS else "3mo"
    try:
        df = yf.Ticker(ticker).history(period=period, interval="1d")
    except Exception as e:
        return f"{ticker}: candle error: {e}"
    if df is None or df.empty:
        return f"{ticker}: no candle data"
    closes = df["Close"]
    first, last = float(closes.iloc[0]), float(closes.iloc[-1])
    chg = (last - first) / first * 100 if first else 0
    hi, lo = float(df["High"].max()), float(df["Low"].min())
    recent = ", ".join(f"{c:.2f}" for c in closes.tail(8))
    return (f"{ticker} {period} price action: {first:.2f} -> {last:.2f} ({chg:+.1f}%), "
            f"period high {hi:.2f}, low {lo:.2f}. last 8 closes: {recent}")


@tool
def get_news(ticker: str) -> str:
    """Recent news headlines for a stock ticker. Use to understand what is currently
    being reported about the company."""
    try:
        items = yf.Ticker(ticker).news[:5]
    except Exception as e:
        return f"{ticker}: news error: {e}"
    heads = []
    for n in items:
        c = n.get("content", n)
        title = c.get("title")
        prov = (c.get("provider") or {}).get("displayName", "") if isinstance(c.get("provider"), dict) else ""
        if title:
            heads.append(f"- {title}" + (f" ({prov})" if prov else ""))
    return f"{ticker} recent news:\n" + ("\n".join(heads) if heads else "(none)")


@tool
def get_analyst_ratings(ticker: str) -> str:
    """Wall Street analyst consensus for a stock ticker: overall rating, number of
    analysts, price targets (mean/high/low), the buy/hold/sell breakdown, and recent
    rating changes. Use to ground an evaluation in professional analyst opinion."""
    try:
        t = yf.Ticker(ticker)
        info = t.info
    except Exception as e:
        return f"{ticker}: ratings error: {e}"

    lines = [f"{ticker} analyst consensus:"]
    rec = info.get("recommendationKey")
    n = info.get("numberOfAnalystOpinions")
    if rec:
        lines.append(f"- rating: {rec}" + (f" ({n} analysts)" if n else ""))
    mean, high, low = info.get("targetMeanPrice"), info.get("targetHighPrice"), info.get("targetLowPrice")
    if mean:
        lines.append(f"- price target: mean ${mean}, high ${high}, low ${low}")

    try:
        r = t.recommendations
        if r is not None and not r.empty:
            row = r.iloc[0]
            lines.append(f"- breakdown: strongBuy {int(row['strongBuy'])}, buy {int(row['buy'])}, "
                         f"hold {int(row['hold'])}, sell {int(row['sell'])}, strongSell {int(row['strongSell'])}")
    except Exception:
        pass

    try:
        ud = t.upgrades_downgrades
        if ud is not None and not ud.empty:
            recent = ud.head(3)
            changes = []
            for date, row in recent.iterrows():
                changes.append(f"{str(date)[:10]} {row['Firm']}: {row['ToGrade']} ({row['Action']})")
            if changes:
                lines.append("- recent changes: " + "; ".join(changes))
    except Exception:
        pass

    return "\n".join(lines) if len(lines) > 1 else f"{ticker}: no analyst ratings available"


@tool
def get_youtube_transcript(url: str) -> str:
    """Fetch the transcript of a YouTube video (e.g. an analyst's stock video) given its
    URL, so you can read what the analyst said. After reading, if the analyst discusses
    chart patterns or price levels, also call get_candles for the relevant tickers."""
    try:
        _, text = get_transcript(url)
        return f"YouTube transcript:\n{text[:8000]}"
    except Exception as e:
        return f"transcript error: {e}"


@tool
def identify_candle_patterns(ticker: str, period: str = "3mo") -> str:
    """Analyse the last 30 daily candles for a ticker and identify well-known candlestick
    patterns (Hammer, Engulfing, Morning Star, etc.). Returns the detected patterns with
    dates, signal direction, and stored interpretation from the strategy library.
    Call this for EVERY evaluate request — it is a required part of the context bundle."""
    return identify_patterns(LLM, ticker, period)


def make_analyst_facts_tool(user_id: str):
    """Returns a get_analyst_facts tool bound to a specific user_id."""
    from app import store as _store

    @tool
    def get_analyst_facts(ticker: str) -> str:
        """Fetch claims that followed analysts have made about this ticker from their
        YouTube videos. Returns what specific analysts said, when, and their stance.
        Call this for every evaluate request to include analyst-sourced intelligence."""
        facts = _store.get_analyst_facts(user_id, ticker)
        if not facts:
            return f"{ticker}: no analyst claims ingested yet for this stock."
        lines = [f"{ticker} — analyst claims from monitored channels:"]
        for f in facts:
            analyst = (f.get("analyst_sources") or {})
            handle = analyst.get("handle", "unknown")
            pub = (f.get("published_at") or "")[:10]
            lines.append(
                f"- [{f['claim_type'].upper()}] {handle} ({pub}): {f['claim']}"
                + (f" | {f['video_title']}" if f.get("video_title") else "")
            )
        return "\n".join(lines)

    return get_analyst_facts


def make_all_analyst_facts_tool(user_id: str):
    """Returns a get_all_analyst_facts tool for when no specific ticker is mentioned."""
    from app import store as _store

    @tool
    def get_all_analyst_facts() -> str:
        """Fetch what the user's followed analysts said THIS WEEK: stock-specific claims from
        the last 7 days, plus strategies/frameworks they teach (evergreen, not time-boxed).
        Use when the user asks what an analyst said, e.g. 'summarize what SRxTrades said' or
        'what has my analyst been saying'. This is a weekly check-in, not a full archive —
        analysts with nothing new this week are reported as such, not skipped."""
        analysts = _store.get_analysts(user_id)
        if not analysts:
            return "No analysts followed yet. Add one first."

        facts = _store.get_all_analyst_facts(user_id, since_days=7)
        strategies = _store.get_analyst_strategies(user_id)

        facts_by_handle: dict[str, list] = {}
        for f in facts:
            handle = (f.get("analyst_sources") or {}).get("handle", "unknown")
            facts_by_handle.setdefault(handle, []).append(f)

        strategies_by_handle: dict[str, list] = {}
        for s in strategies:
            strategies_by_handle.setdefault(s.get("analyst_handle", "unknown"), []).append(s)

        lines = ["What your followed analysts said in the past 7 days:"]
        for a in analysts:
            handle = a.get("handle", "unknown")
            handle_facts = facts_by_handle.get(handle, [])
            if not handle_facts:
                lines.append(f"- {handle}: no new videos in the past week.")
                continue
            lines.append(f"- {handle}:")
            for f in handle_facts:
                pub = (f.get("published_at") or "")[:10]
                lines.append(
                    f"  - [{f['claim_type'].upper()}] {f['ticker']} ({pub}): {f['claim']}"
                    + (f" | {f['video_title']}" if f.get("video_title") else "")
                )

        if strategies:
            lines.append("\nStrategies and frameworks taught by your followed analysts:")
            for s in strategies:
                lines.append(
                    f"- [{s.get('analyst_handle', 'unknown')}] {s['name']}: {s['description']}"
                    + (f" | {s.get('source_url', '')}" if s.get('source_url') else "")
                )

        return "\n".join(lines)

    return get_all_analyst_facts


TOOLS = [
    get_market_data,
    get_candles,
    get_news,
    get_analyst_ratings,
    get_youtube_transcript,
    identify_candle_patterns,
]
# get_analyst_facts is user-scoped; injected per-request in graph.py via make_analyst_facts_tool()
