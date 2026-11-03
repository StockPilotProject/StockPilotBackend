"""
Tool registry for the context-gathering agent. Each tool returns a compact
text snippet (kept small to control tokens) that becomes part of the context
bundle the synthesis step reasons over.

Adding a new capability = adding a @tool here and listing it in TOOLS.
"""
import logging
import uuid
from datetime import datetime, timezone
import yfinance as yf
from langchain_core.tools import tool
from app.tools.youtube import TranscriptBlocked, get_transcript
from app.config import LLM
from app.tools.candle_patterns import identify_patterns
from app.tools.underlying_context import get_underlying_context, _action_label, _clean_recommendation_key

logger = logging.getLogger(__name__)


def _log_tool_error(tool_name: str, exc: BaseException, **context) -> str:
    """Log an upstream tool exception with a correlation id and return the id.

    The exception TYPE and message are only ever logged server-side. Callers
    return a static classified message to the LLM/UI so that upstream endpoint,
    transport, or argument detail cannot leak into the chat answer.
    """
    correlation_id = uuid.uuid4().hex[:12]
    extra = " ".join(f"{k}=%s" for k in context)
    args = list(context.values())
    logger.error(
        "Tool error | tool=%s correlation_id=%s exc_type=%s " + extra + " detail=%s",
        tool_name, correlation_id, type(exc).__name__, *args, exc,
    )
    return correlation_id

_VALID_PERIODS = {"1mo", "3mo", "6mo", "1y", "2y", "5y"}


@tool
def get_market_data(ticker: str) -> str:
    """Live fundamentals for a stock ticker: current price, P/E ratio, 52-week range,
    and market cap. Use for current valuation and basic fundamentals."""
    try:
        info = yf.Ticker(ticker).info
    except Exception as e:
        _log_tool_error("get_market_data", e, ticker=ticker)
        return f"{ticker}: market data unavailable"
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
        _log_tool_error("get_candles", e, ticker=ticker, period=period)
        return f"{ticker}: candle data unavailable"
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
        _log_tool_error("get_news", e, ticker=ticker)
        return f"{ticker}: news unavailable"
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
        _log_tool_error("get_analyst_ratings", e, ticker=ticker)
        return f"{ticker}: analyst ratings unavailable"

    lines = [f"{ticker} analyst consensus:"]
    rec = _clean_recommendation_key(info.get("recommendationKey"))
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
                changes.append(f"{str(date)[:10]} {row['Firm']}: {row['ToGrade']} ({_action_label(row['Action'])})")
            if changes:
                lines.append("- recent changes: " + "; ".join(changes))
    except Exception:
        pass

    return "\n".join(lines) if len(lines) > 1 else f"{ticker}: no analyst ratings available"


_MARKET_INDEXES = [("^GSPC", "S&P 500"), ("^DJI", "Dow Jones"), ("^IXIC", "Nasdaq")]
_MOVER_LABELS = {"day_gainers": "Day gainers", "day_losers": "Day losers", "most_actives": "Most active"}


# ── Structured data helpers (shared by the @tool text versions below AND the
# market_brief agent, which needs real structured fields, not flattened text) ──

def fetch_index_data() -> list[dict]:
    """[{symbol, name, price, change_pct}] for the major US indexes. change_pct/price
    are None on a per-index fetch failure rather than dropping the row."""
    out = []
    for symbol, name in _MARKET_INDEXES:
        try:
            info = yf.Ticker(symbol).info
            out.append({
                "symbol": symbol,
                "name": name,
                "price": info.get("regularMarketPrice"),
                "change_pct": info.get("regularMarketChangePercent"),
            })
        except Exception:
            out.append({"symbol": symbol, "name": name, "price": None, "change_pct": None})
    return out


def fetch_market_news(limit: int = 8) -> list[dict]:
    """[{title, source, summary, url, published_at}] general market-wide news."""
    try:
        items = yf.Ticker("^GSPC").news[:limit]
    except Exception:
        return []
    out = []
    for n in items:
        c = n.get("content", n)
        title = c.get("title")
        if not title:
            continue
        out.append({
            "title": title,
            "source": (c.get("provider") or {}).get("displayName", ""),
            "summary": c.get("summary", ""),
            "url": (c.get("clickThroughUrl") or c.get("canonicalUrl") or {}).get("url"),
            "published_at": c.get("pubDate"),
        })
    return out


def fetch_market_movers(category: str = "day_gainers", count: int = 8) -> list[dict]:
    """[{symbol, name, price, change_pct}] for a yfinance predefined screener category."""
    category = category if category in _MOVER_LABELS else "day_gainers"
    try:
        res = yf.screen(category, count=count)
    except Exception:
        return []
    out = []
    for q in res.get("quotes", []):
        symbol = q.get("symbol")
        if not symbol:
            continue
        out.append({
            "symbol": symbol,
            "name": q.get("shortName", ""),
            "price": q.get("regularMarketPrice"),
            "change_pct": q.get("regularMarketChangePercent"),
        })
    return out


def fetch_earnings_report(ticker: str, within_days: int = 10) -> dict | None:
    """Most recent earnings report for `ticker` if it fell within the last `within_days`
    days, else None (so callers can skip tickers with nothing recent to show)."""
    try:
        ed = yf.Ticker(ticker).get_earnings_dates(limit=4)
    except Exception:
        return None
    if ed is None or ed.empty:
        return None
    now = datetime.now(timezone.utc)
    for report_date, row in ed.iterrows():
        reported = row.get("Reported EPS")
        if reported is None or (hasattr(reported, "__class__") and str(reported) == "nan"):
            continue
        dt = report_date.to_pydatetime()
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if (now - dt).days > within_days or dt > now:
            continue
        estimate = row.get("EPS Estimate")
        surprise = row.get("Surprise(%)")
        return {
            "ticker": ticker,
            "date": dt.date().isoformat(),
            "eps_estimate": float(estimate) if estimate is not None and str(estimate) != "nan" else None,
            "eps_actual": float(reported),
            "surprise_pct": float(surprise) if surprise is not None and str(surprise) != "nan" else None,
        }
    return None


@tool
def get_market_trend() -> str:
    """Today's overall market picture: S&P 500 / Dow / Nasdaq performance plus general
    market-wide news (not tied to one stock). Use for broad questions like 'why is the
    market red today', 'how are stocks doing today', or 'summarize stock news today' —
    NOT for a question about one specific ticker (use get_news/get_market_data for that)."""
    lines = ["Major indexes today:"]
    for idx in fetch_index_data():
        if idx["price"] is not None and idx["change_pct"] is not None:
            lines.append(f"- {idx['name']}: {idx['price']:.2f} ({idx['change_pct']:+.2f}%)")
        else:
            lines.append(f"- {idx['name']}: no data")

    news = fetch_market_news(6)
    lines.append("\nGeneral market news:")
    if news:
        lines.extend(f"- {n['title']}" + (f" ({n['source']})" if n["source"] else "") for n in news)
    else:
        lines.append("(none)")

    return "\n".join(lines)


@tool
def get_market_movers(category: str = "day_gainers") -> str:
    """Today's biggest-moving stocks market-wide. category is one of: 'day_gainers'
    (default, biggest % gains), 'day_losers' (biggest % drops), 'most_actives' (highest
    trading volume). Use for 'top stocks today', 'what's up big today', 'biggest losers
    today', 'most active stocks' — NOT for a specific ticker's own performance."""
    category = category if category in _MOVER_LABELS else "day_gainers"
    movers = fetch_market_movers(category, count=8)
    if not movers:
        return f"No {category.replace('_', ' ')} data available."
    lines = [f"{_MOVER_LABELS[category]} today:"]
    for m in movers:
        pct_str = f"{m['change_pct']:+.2f}%" if m["change_pct"] is not None else "n/a"
        price_str = f"${m['price']:.2f}" if m["price"] is not None else "n/a"
        lines.append(f"- {m['symbol']} ({m['name']}): {price_str}, {pct_str}")
    return "\n".join(lines)


@tool
def get_earnings_report(ticker: str) -> str:
    """Most recent earnings report for a ticker, if it reported within the last 10 days:
    EPS actual vs. estimate and the surprise %. Returns a clear 'nothing recent' message
    otherwise. Use when a stock in the news/discussion may have just reported earnings."""
    report = fetch_earnings_report(ticker)
    if not report:
        return f"{ticker}: no earnings report in the last 10 days."
    beat_miss = "beat" if (report["surprise_pct"] or 0) >= 0 else "missed"
    return (
        f"{ticker} reported {report['date']}: EPS ${report['eps_actual']:.2f} vs. "
        f"${report['eps_estimate']:.2f} estimate"
        + (f" ({beat_miss} by {abs(report['surprise_pct']):.1f}%)" if report["surprise_pct"] is not None else "")
    )


@tool
def get_youtube_transcript(url: str) -> str:
    """Fetch the transcript of a YouTube video (e.g. an analyst's stock video) given its
    URL, so you can read what the analyst said. After reading, if the analyst discusses
    chart patterns or price levels, also call get_candles for the relevant tickers."""
    try:
        _, text = get_transcript(url)
        return f"YouTube transcript:\n{text[:8000]}"
    except TranscriptBlocked as e:
        _log_tool_error("get_youtube_transcript", e)
        return "transcript unavailable"
    except ValueError as e:
        # ValueError is raised by get_transcript for input/content-level problems
        # (bad URL, no captions, private video). The caller input is already
        # under the user's control, so echoing the ValueError text itself does
        # not leak internal/upstream detail. We still redact the generic
        # "Could not fetch transcript: ..." wrapper, which embeds raw
        # requests/urllib3/proxy exception text.
        msg = str(e)
        if msg.startswith("Could not fetch transcript"):
            _log_tool_error("get_youtube_transcript", e)
            return "transcript unavailable"
        return f"transcript unavailable: {msg}"
    except Exception as e:
        _log_tool_error("get_youtube_transcript", e)
        return "transcript unavailable"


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
    get_underlying_context,
    get_market_data,
    get_candles,
    get_news,
    get_analyst_ratings,
    get_market_trend,
    get_market_movers,
    get_earnings_report,
    get_youtube_transcript,
    identify_candle_patterns,
]
# get_analyst_facts is user-scoped; injected per-request in graph.py via make_analyst_facts_tool()
