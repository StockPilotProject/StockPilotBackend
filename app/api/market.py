import logging
import re
import uuid
import yfinance as yf
from fastapi import APIRouter, Depends, HTTPException
from app.auth import get_current_user_id
from app.tools.underlying_context import get_market_vix

logger = logging.getLogger(__name__)
router = APIRouter()

_VALID_PERIODS = {"1mo", "3mo", "6mo", "1y", "2y", "5y", "ytd", "max"}
_VALID_INTERVALS = {"1d", "1wk", "1mo"}

# Allow-list patterns applied before any upstream call so caller-controlled text
# cannot reach (and be echoed from) an upstream client exception string.
# Covers common equity/ETF symbols including exchange suffixes (e.g. BRK.B,
# RELIANCE.NS) and short company-name search fragments.
_TICKER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-^]{0,19}$")
_SEARCH_Q_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .&\-^]{0,63}$")


@router.get("/market/vix")
def market_vix(user_id: str = Depends(get_current_user_id)):
    """Broad-market VIX (not per-stock) — cached server-side, refreshed at most
    once per trading day after market open. Shown once on the Dashboard rather
    than repeated on every evaluation card."""
    return get_market_vix()


@router.get("/stock/search")
def search_stocks(q: str, user_id: str = Depends(get_current_user_id)):
    """Symbol/company-name autocomplete backed by Yahoo search.
    Returns equities and ETFs only; used by the portfolio add form."""
    q = q.strip()
    if len(q) < 1:
        return {"results": []}
    if not _SEARCH_Q_RE.match(q):
        # Reject attacker-chosen text before it reaches the upstream client, so
        # its exception string can't later be surfaced to the caller.
        raise HTTPException(status_code=400, detail="Invalid search query")
    try:
        s = yf.Search(q, max_results=8)
        quotes = s.quotes or []
    except Exception:
        correlation_id = uuid.uuid4().hex
        logger.exception("Stock search failed for %r [cid=%s]", q, correlation_id)
        raise HTTPException(
            status_code=502,
            detail=f"Market data temporarily unavailable (correlation_id={correlation_id})",
        )

    results = [
        {
            "symbol": item.get("symbol", "").upper(),
            "name": item.get("shortname") or item.get("longname") or "",
            "exchange": item.get("exchDisp", ""),
            "type": item.get("quoteType", ""),
        }
        for item in quotes
        if item.get("symbol") and item.get("quoteType") in ("EQUITY", "ETF")
    ]
    return {"results": results}


@router.get("/stock/{ticker}/candles")
def get_candles(
    ticker: str,
    period: str = "6mo",
    interval: str = "1d",
    user_id: str = Depends(get_current_user_id),
):
    """OHLC candle data for a ticker, for charting and (later) pattern detection."""
    if period not in _VALID_PERIODS:
        period = "6mo"
    if interval not in _VALID_INTERVALS:
        interval = "1d"
    if not _TICKER_RE.match(ticker or ""):
        # Validate before invoking the upstream so attacker-chosen text does
        # not get embedded in a yfinance/requests exception string.
        raise HTTPException(status_code=400, detail="Invalid ticker")

    try:
        df = yf.Ticker(ticker).history(period=period, interval=interval)
    except Exception:
        correlation_id = uuid.uuid4().hex
        logger.exception("Candle fetch failed for %s [cid=%s]", ticker, correlation_id)
        raise HTTPException(
            status_code=502,
            detail=f"Market data temporarily unavailable (correlation_id={correlation_id})",
        )

    if df is None or df.empty:
        raise HTTPException(status_code=404, detail=f"No candle data for {ticker.upper()}")

    candles = [
        {
            "time": idx.strftime("%Y-%m-%d"),
            "open": round(float(row["Open"]), 2),
            "high": round(float(row["High"]), 2),
            "low": round(float(row["Low"]), 2),
            "close": round(float(row["Close"]), 2),
            "volume": int(row["Volume"]) if row["Volume"] == row["Volume"] else 0,
        }
        for idx, row in df.iterrows()
    ]
    return {"ticker": ticker.upper(), "period": period, "interval": interval, "candles": candles}
