"""
Build an UnderlyingContext snapshot for a ticker (type-aware, provenance-tagged).

Two entry points:
  fetch_underlying_context(ticker) -> UnderlyingContext   (structured; trades engine + agents)
  get_underlying_context           -> @tool text snippet   (LLM context bundle; stock evaluation)

Read-only. Everything degrades gracefully — yfinance fields go None intermittently,
and an INDEX has no fundamentals/earnings. Design ref: docs/trades-architecture.md §1a.
"""
import logging
from datetime import datetime, timezone, time
from zoneinfo import ZoneInfo
import yfinance as yf
from langchain_core.tools import tool

from app.models.underlying_context import (
    UnderlyingContext, Fundamentals, AnalystSentiment, Catalysts, Volatility, NewsItem,
)

logger = logging.getLogger(__name__)

_NEWS_LIMIT = 5
_SUMMARY_MAX = 400


def _vix_regime(vix: float | None) -> str | None:
    if vix is None:
        return None
    if vix < 15:
        return "calm"
    if vix < 20:
        return "normal"
    if vix < 30:
        return "elevated"
    return "fear"


def _fetch_vix() -> float | None:
    try:
        info = yf.Ticker("^VIX").info
        return info.get("regularMarketPrice") or info.get("previousClose")
    except Exception:
        return None


_ET = ZoneInfo("America/New_York")
_MARKET_OPEN = time(9, 30)
_vix_cache: dict = {"vix": None, "regime": None, "fetched_at": None}


def _vix_cache_stale(now_et: datetime) -> bool:
    fetched_at = _vix_cache["fetched_at"]
    if fetched_at is None:
        return True
    if fetched_at.date() == now_et.date():
        return False
    # New calendar day since the last fetch — only refresh once the market has
    # actually opened, so a request at 2am doesn't refetch pre-market noise.
    return now_et.time() >= _MARKET_OPEN


def get_market_vix() -> dict:
    """VIX is broad-market, not per-stock — cached and refreshed at most once per
    trading day (after market open) instead of hit fresh on every evaluation call."""
    now_et = datetime.now(_ET)
    if _vix_cache_stale(now_et):
        vix = _fetch_vix()
        _vix_cache["vix"] = vix
        _vix_cache["regime"] = _vix_regime(vix)
        _vix_cache["fetched_at"] = now_et
    return {
        "vix": _vix_cache["vix"],
        "regime": _vix_cache["regime"],
        "as_of": _vix_cache["fetched_at"].isoformat() if _vix_cache["fetched_at"] else None,
    }


def _trim_summary(text: str, limit: int = _SUMMARY_MAX) -> str:
    """Trim at the last sentence boundary within `limit` chars rather than a hard cut
    mid-sentence, falling back to an ellipsis only when no boundary is found."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    last_period = cut.rfind(". ")
    if last_period > limit * 0.4:
        return cut[:last_period + 1]
    return cut.rstrip() + "…"


def _fetch_news(tk: "yf.Ticker") -> list[NewsItem]:
    """Recency-ordered, deduped, capped — never a raw dump (docs §1a)."""
    try:
        items = tk.news or []
    except Exception:
        return []
    out: list[NewsItem] = []
    seen: set[str] = set()
    for n in items:
        c = n.get("content", n)
        title = c.get("title")
        if not title or title in seen:
            continue
        seen.add(title)
        prov = c.get("provider")
        raw_summary = c.get("summary") or ""
        summary = _trim_summary(raw_summary) if raw_summary else None
        out.append(NewsItem(
            title=title,
            source=(prov or {}).get("displayName") if isinstance(prov, dict) else None,
            summary=summary,
            url=(c.get("clickThroughUrl") or c.get("canonicalUrl") or {}).get("url"),
            published_at=c.get("pubDate"),
        ))
        if len(out) >= _NEWS_LIMIT:
            break
    return out


_ACTION_LABELS = {
    "init": "initiated", "main": "maintained", "reit": "reiterated",
    "up": "upgrade", "down": "downgrade",
}


def _action_label(action: str) -> str:
    """yfinance's upgrades_downgrades Action field is abbreviated (reit/main/up/down/init) —
    expand it to a readable word for display."""
    return _ACTION_LABELS.get((action or "").strip().lower(), action)


def _clean_recommendation_key(key: str | None) -> str | None:
    """yfinance returns the literal string "none" (not Python None) when Yahoo has no
    analyst consensus for a ticker — normalize that sentinel to actual None so it isn't
    displayed as a real rating."""
    return None if not key or key.strip().lower() == "none" else key


def _analyst(tk: "yf.Ticker", info: dict) -> AnalystSentiment:
    a = AnalystSentiment(
        recommendation_key=_clean_recommendation_key(info.get("recommendationKey")),
        recommendation_mean=info.get("recommendationMean"),
        num_analysts=info.get("numberOfAnalystOpinions"),
        target_low=info.get("targetLowPrice"),
        target_mean=info.get("targetMeanPrice"),
        target_high=info.get("targetHighPrice"),
    )
    try:
        r = tk.recommendations
        if r is not None and not r.empty:
            row = r.iloc[0]
            a.strong_buy = int(row["strongBuy"]); a.buy = int(row["buy"])
            a.hold = int(row["hold"]); a.sell = int(row["sell"]); a.strong_sell = int(row["strongSell"])
    except Exception:
        pass
    try:
        ud = tk.upgrades_downgrades
        if ud is not None and not ud.empty:
            for date, row in ud.head(3).iterrows():
                a.recent_changes.append(f"{str(date)[:10]} {row['Firm']}: {row['ToGrade']} ({_action_label(row['Action'])})")
    except Exception:
        pass
    return a


def _catalysts(info: dict) -> Catalysts:
    c = Catalysts()
    ts = info.get("earningsTimestamp")
    if ts:
        try:
            d = datetime.fromtimestamp(ts, tz=timezone.utc)
            c.next_earnings_date = d.date().isoformat()
            c.days_to_earnings = (d.date() - datetime.now(timezone.utc).date()).days
        except Exception:
            pass
    # upcoming_macro (CPI/NFP/FOMC) left empty until a macro calendar source (FRED) is wired — docs §1a / §8
    return c


def fetch_underlying_context(ticker: str) -> UnderlyingContext:
    """Fetch a full, type-aware context snapshot for `ticker`."""
    ticker = ticker.strip().upper()
    ctx = UnderlyingContext(ticker=ticker, fetched_at=datetime.now(timezone.utc).isoformat(),
                            sources=["yfinance", "vix"])
    try:
        tk = yf.Ticker(ticker)
        info = tk.info or {}
    except Exception as e:
        logger.warning("UnderlyingContext | %s fetch failed: %s", ticker, e)
        ctx.valid = False
        return ctx

    price = info.get("currentPrice") or info.get("regularMarketPrice")
    qtype = info.get("quoteType")
    if not price and qtype != "INDEX":
        ctx.valid = False
        return ctx

    ctx.quote_type = qtype
    ctx.name = info.get("shortName") or info.get("longName")
    ctx.business_summary = info.get("longBusinessSummary")

    if qtype == "ETF":
        ctx.category = info.get("category")
        ctx.fund_family = info.get("fundFamily")
    else:
        ctx.sector = info.get("sector")
        ctx.industry = info.get("industry")

    ctx.fundamentals = Fundamentals(
        price=price,
        market_cap=info.get("marketCap") or info.get("totalAssets"),
        pe=info.get("trailingPE"),
        forward_pe=info.get("forwardPE"),
        beta=info.get("beta"),
        week_52_high=info.get("fiftyTwoWeekHigh"),
        week_52_low=info.get("fiftyTwoWeekLow"),
        dividend_yield=info.get("dividendYield"),
    )

    # Analyst sentiment + earnings only meaningful for equities.
    if qtype == "EQUITY":
        ctx.analyst = _analyst(tk, info)
        ctx.catalysts = _catalysts(info)

    vix_snapshot = get_market_vix()
    is_broad_index = qtype == "INDEX" or ticker in {"SPY", "^GSPC", "^SPX", "QQQ", "^NDX", "IWM", "^RUT"}
    ctx.volatility = Volatility(
        vix=vix_snapshot["vix"],
        vix_regime=vix_snapshot["regime"],
        iv_rank=None,  # historical single-name IV not sourced yet (docs §3c "owed")
        note=("VIX is the broad-market 30-day IV; a direct IV rank for this name is not yet sourced."
              if not is_broad_index else "VIX ~ this index's own 30-day implied vol."),
    )

    ctx.news = _fetch_news(tk)
    logger.info("UnderlyingContext | %s (%s) price=%s analysts=%s news=%d",
                ticker, qtype, price, ctx.analyst.num_analysts, len(ctx.news))
    return ctx


def format_underlying_context(ctx: UnderlyingContext) -> str:
    """Compact text rendering for the LLM context bundle (token-controlled)."""
    if not ctx.valid:
        return f"{ctx.ticker}: no data (invalid ticker?)"
    f = ctx.fundamentals
    a = ctx.analyst
    lines = []
    cls = " / ".join(x for x in ([ctx.sector, ctx.industry] if ctx.quote_type == "EQUITY"
                                 else [ctx.category, ctx.fund_family]) if x)
    lines.append(f"{ctx.ticker} ({ctx.name or ''}) — {ctx.quote_type or '?'}" + (f" | {cls}" if cls else ""))
    if ctx.business_summary:
        lines.append(f"Focus: {ctx.business_summary[:220]}")
    cap = f"${f.market_cap/1e9:.1f}B" if f.market_cap else "n/a"
    lines.append(
        f"Price ${f.price}, mkt cap {cap}, P/E {f.pe or 'n/a'}"
        + (f" (fwd {f.forward_pe:.1f})" if f.forward_pe else "")
        + (f", beta {f.beta:.2f}" if f.beta is not None else "")
        + (f", 52w ${f.week_52_low}-${f.week_52_high}" if f.week_52_high else "")
    )
    if a.recommendation_key or a.target_mean:
        dist = (f" | dist SB{a.strong_buy}/B{a.buy}/H{a.hold}/S{a.sell}/SS{a.strong_sell}"
                if a.strong_buy is not None else "")
        tgt = (f" | targets low {a.target_low}/mean {a.target_mean}/high {a.target_high}"
               if a.target_mean else "")
        lines.append(
            f"Analyst (data point, lags): {a.recommendation_key or 'n/a'}"
            + (f" ({a.num_analysts} analysts, mean {a.recommendation_mean:.2f})" if a.recommendation_mean else "")
            + tgt + dist
        )
        if a.recent_changes:
            lines.append("  recent: " + "; ".join(a.recent_changes))
    c = ctx.catalysts
    if c.next_earnings_date:
        lines.append(f"Next earnings: {c.next_earnings_date}"
                     + (f" ({c.days_to_earnings}d) — a scheduled volatility event" if c.days_to_earnings is not None else ""))
    v = ctx.volatility
    if v.vix is not None:
        lines.append(f"Volatility: VIX {v.vix:.1f} ({v.vix_regime})"
                     + (f" — {v.note}" if v.note else ""))
    if ctx.news:
        lines.append("News:")
        for n in ctx.news:
            lines.append(f"- {n.title}" + (f" ({n.source})" if n.source else ""))
            if n.summary:
                lines.append(f"  {n.summary}")
            if n.url:
                lines.append(f"  Read: {n.url}")
    return "\n".join(lines)


@tool
def get_underlying_context(ticker: str) -> str:
    """Full context snapshot for a stock/ETF/index: what the company does, fundamentals
    (price, P/E, beta, 52-week range), Wall Street analyst consensus + price targets +
    recent rating changes, the next earnings date (a scheduled volatility event), the
    current volatility regime (VIX), and recent curated news. Use this as the primary
    grounding for evaluating or researching any ticker — it replaces calling market data,
    analyst ratings, and news separately."""
    try:
        return format_underlying_context(fetch_underlying_context(ticker))
    except Exception as e:
        import uuid as _uuid
        correlation_id = _uuid.uuid4().hex[:12]
        logger.error(
            "Tool error | tool=get_underlying_context correlation_id=%s exc_type=%s ticker=%s detail=%s",
            correlation_id, type(e).__name__, ticker, e,
        )
        return f"{ticker}: underlying context unavailable"
