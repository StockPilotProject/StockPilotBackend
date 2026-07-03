"""
Portfolio summary endpoint — returns today's P&L and total unrealized gain/loss
for every holding, using yfinance for live prices and DB for shares/avg_cost.
"""
import logging
import yfinance as yf
from fastapi import APIRouter, Depends
from app.auth import get_current_user_id
from app import store

logger = logging.getLogger(__name__)
router = APIRouter()


def _fetch_price_data(ticker: str) -> dict:
    try:
        info = yf.Ticker(ticker).info
        price = info.get("currentPrice") or info.get("regularMarketPrice") or 0
        prev_close = info.get("previousClose") or price
        name = info.get("shortName") or ticker
        return {"price": price, "prev_close": prev_close, "name": name}
    except Exception as e:
        logger.warning("portfolio_summary | price fetch failed for %s: %s", ticker, e)
        return {"price": 0, "prev_close": 0, "name": ticker}


@router.get("/portfolio-summary")
def portfolio_summary(user_id: str = Depends(get_current_user_id)):
    holdings = store.get_holdings(user_id)
    if not holdings:
        return {"holdings": [], "totals": None}

    rows = []
    for h in holdings:
        ticker = h["ticker"]
        shares = float(h.get("shares") or 0)
        avg_cost = h.get("avg_cost")
        if avg_cost is not None:
            avg_cost = float(avg_cost)

        pd = _fetch_price_data(ticker)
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
    # Daily P&L = sum of (daily_change_per_share * shares)
    total_daily_pnl = sum(r["daily_change"] * r["shares"] for r in rows)
    # Prev total value to compute portfolio-level daily %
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
