"""
Portfolio summary endpoint - returns today's P&L and total unrealized gain/loss
for every holding, using yfinance for live prices and DB for shares/avg_cost.

Resource bounds (CWE-770):
* The endpoint is async; the blocking yfinance call runs on a worker thread
  under an overall deadline so one slow upstream can't pin a FastAPI worker.
* Holdings are sliced to _MAX_HOLDINGS_PER_SUMMARY before any outbound fetch;
  the per-user cap in app/store.upsert_holding is the primary bound and this
  slice is a secondary guard for broker-synced or legacy rows.
* Quotes are fetched in a single yf.Tickers(...) batch (not N sequential
  .info calls) and cached process-wide for a short TTL so bursts of requests
  collapse onto one upstream call per symbol.
"""
import asyncio
import logging
import threading
import time

import anyio
import yfinance as yf
from fastapi import APIRouter, Depends
from app.auth import get_current_user_id
from app import store

logger = logging.getLogger(__name__)
router = APIRouter()

_MAX_HOLDINGS_PER_SUMMARY = 100
_PRICE_FETCH_TIMEOUT_S = 10.0
_PRICE_CACHE_TTL_S = 30.0
_price_cache: dict[str, tuple[float, dict]] = {}
_price_cache_lock = threading.Lock()


def _cache_get(ticker: str) -> dict | None:
    now = time.monotonic()
    with _price_cache_lock:
        entry = _price_cache.get(ticker)
        if entry is None:
            return None
        expires_at, data = entry
        if expires_at < now:
            _price_cache.pop(ticker, None)
            return None
        return data


def _cache_put(ticker: str, data: dict) -> None:
    with _price_cache_lock:
        _price_cache[ticker] = (time.monotonic() + _PRICE_CACHE_TTL_S, data)


def _default_price(ticker: str) -> dict:
    return {"price": 0, "prev_close": 0, "name": ticker}


def _extract_price(ticker: str, info: dict | None) -> dict:
    if not info:
        return _default_price(ticker)
    price = info.get("currentPrice") or info.get("regularMarketPrice") or 0
    prev_close = info.get("previousClose") or price
    name = info.get("shortName") or ticker
    return {"price": price, "prev_close": prev_close, "name": name}


def _fetch_prices_batched(tickers: list[str]) -> dict[str, dict]:
    if not tickers:
        return {}
    out: dict[str, dict] = {}
    try:
        batch = yf.Tickers(" ".join(tickers))
        ticker_map = getattr(batch, "tickers", {}) or {}
        for symbol in tickers:
            t = ticker_map.get(symbol) or ticker_map.get(symbol.upper())
            if t is None:
                out[symbol] = _default_price(symbol)
                continue
            try:
                info = t.info
            except Exception as e:
                logger.warning(
                    "portfolio_summary | price fetch failed for %s: %s", symbol, e
                )
                out[symbol] = _default_price(symbol)
                continue
            out[symbol] = _extract_price(symbol, info)
    except Exception as e:
        logger.warning("portfolio_summary | batched price fetch failed: %s", e)
        for symbol in tickers:
            out.setdefault(symbol, _default_price(symbol))
    return out


async def _fetch_prices(tickers: list[str]) -> dict[str, dict]:
    results: dict[str, dict] = {}
    misses: list[str] = []
    for sym in tickers:
        cached = _cache_get(sym)
        if cached is not None:
            results[sym] = cached
        else:
            misses.append(sym)

    if not misses:
        return results

    try:
        fetched = await asyncio.wait_for(
            anyio.to_thread.run_sync(_fetch_prices_batched, misses),
            timeout=_PRICE_FETCH_TIMEOUT_S,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "portfolio_summary | batched price fetch exceeded %.1fs for %d symbols",
            _PRICE_FETCH_TIMEOUT_S,
            len(misses),
        )
        fetched = {sym: _default_price(sym) for sym in misses}

    for sym in misses:
        data = fetched.get(sym) or _default_price(sym)
        results[sym] = data
        if data.get("price"):
            _cache_put(sym, data)

    return results


@router.get("/portfolio-summary")
async def portfolio_summary(user_id: str = Depends(get_current_user_id)):
    holdings = await anyio.to_thread.run_sync(store.get_holdings, user_id)
    if not holdings:
        return {"holdings": [], "totals": None}

    if len(holdings) > _MAX_HOLDINGS_PER_SUMMARY:
        logger.info(
            "portfolio_summary | user=%s has %d holdings; truncating to %d",
            user_id,
            len(holdings),
            _MAX_HOLDINGS_PER_SUMMARY,
        )
        holdings = holdings[:_MAX_HOLDINGS_PER_SUMMARY]

    unique_tickers: list[str] = []
    seen: set[str] = set()
    for h in holdings:
        t = h["ticker"]
        if t not in seen:
            seen.add(t)
            unique_tickers.append(t)

    price_map = await _fetch_prices(unique_tickers)

    rows = []
    for h in holdings:
        ticker = h["ticker"]
        shares = float(h.get("shares") or 0)
        avg_cost = h.get("avg_cost")
        if avg_cost is not None:
            avg_cost = float(avg_cost)

        pd = price_map.get(ticker) or _default_price(ticker)
        price = pd["price"]
        prev_close = pd["prev_close"]

        daily_change = price - prev_close
        daily_change_pct = (daily_change / prev_close * 100) if prev_close else 0
        value = price * shares
        unrealized = (price - avg_cost) * shares if avg_cost is not None else None
        unrealized_pct = ((price - avg_cost) / avg_cost * 100) if avg_cost else None

        rows.append({
            "ticker": ticker,
            "name": pd["name"],
            "shares": shares,
            "avg_cost": round(avg_cost, 2) if avg_cost is not None else None,
            "current_price": round(price, 2),
            "prev_close": round(prev_close, 2),
            "daily_change": round(daily_change, 2),
            "daily_change_pct": round(daily_change_pct, 2),
            "value": round(value, 2),
            "unrealized_pnl": round(unrealized, 2) if unrealized is not None else None,
            "unrealized_pnl_pct": round(unrealized_pct, 2) if unrealized_pct is not None else None,
        })

    total_value = sum(r["value"] for r in rows)
    total_daily_pnl = sum(r["daily_change"] * r["shares"] for r in rows)
    prev_total = sum(r["prev_close"] * r["shares"] for r in rows)
    total_daily_pct = (total_daily_pnl / prev_total * 100) if prev_total else 0

    holdings_with_cost = [r for r in rows if r["unrealized_pnl"] is not None]
    total_unrealized = sum(r["unrealized_pnl"] for r in holdings_with_cost) if holdings_with_cost else None
    total_cost = sum((r["avg_cost"] or 0) * r["shares"] for r in holdings_with_cost) if holdings_with_cost else None
    total_unrealized_pct = (total_unrealized / total_cost * 100) if total_cost else None

    return {
        "holdings": rows,
        "totals": {
            "portfolio_value": round(total_value, 2),
            "daily_pnl": round(total_daily_pnl, 2),
            "daily_pnl_pct": round(total_daily_pct, 2),
            "unrealized_pnl": round(total_unrealized, 2) if total_unrealized is not None else None,
            "unrealized_pnl_pct": round(total_unrealized_pct, 2) if total_unrealized_pct is not None else None,
        },
    }
