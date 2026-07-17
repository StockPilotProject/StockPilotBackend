"""
UnderlyingContext — the shared, type-aware data snapshot for a ticker.

Consumed by BOTH the options trade-proposal engine (as part of the shared-facts
bundle) and the existing stock evaluation / research agents. Every field is
Optional and degrades gracefully — an index has no earnings/fundamentals, a
data source may return None intermittently.

Design ref: docs/trades-architecture.md §1a.
"""
from pydantic import BaseModel
from typing import Optional, List


class NewsItem(BaseModel):
    title: str
    source: Optional[str] = None
    summary: Optional[str] = None
    url: Optional[str] = None
    published_at: Optional[str] = None


class Fundamentals(BaseModel):
    price: Optional[float] = None
    market_cap: Optional[float] = None
    pe: Optional[float] = None
    forward_pe: Optional[float] = None
    beta: Optional[float] = None
    week_52_high: Optional[float] = None
    week_52_low: Optional[float] = None
    dividend_yield: Optional[float] = None


class AnalystSentiment(BaseModel):
    """Sell-side consensus — a DATA POINT, not a recommendation (it lags)."""
    recommendation_key: Optional[str] = None       # "buy", "strong_buy", ...
    recommendation_mean: Optional[float] = None     # 1 (strong buy) .. 5 (strong sell)
    num_analysts: Optional[int] = None
    strong_buy: Optional[int] = None
    buy: Optional[int] = None
    hold: Optional[int] = None
    sell: Optional[int] = None
    strong_sell: Optional[int] = None
    target_low: Optional[float] = None
    target_mean: Optional[float] = None
    target_high: Optional[float] = None
    recent_changes: List[str] = []                  # "2026-06-05 UBS: Buy (main)"


class Catalysts(BaseModel):
    next_earnings_date: Optional[str] = None        # ISO date; equities only
    days_to_earnings: Optional[int] = None
    upcoming_macro: List[str] = []                  # CPI/NFP/FOMC — populated when a macro source is wired


class Volatility(BaseModel):
    vix: Optional[float] = None                     # 30-day index IV proxy
    vix_regime: Optional[str] = None                # calm / normal / elevated / fear
    iv_rank: Optional[float] = None                 # None for single stocks (no historical IV source yet)
    note: Optional[str] = None


class UnderlyingContext(BaseModel):
    ticker: str
    valid: bool = True                              # False if ticker not found
    quote_type: Optional[str] = None               # EQUITY / ETF / INDEX
    name: Optional[str] = None
    sector: Optional[str] = None                   # equity
    industry: Optional[str] = None                 # equity
    category: Optional[str] = None                 # ETF
    fund_family: Optional[str] = None              # ETF
    business_summary: Optional[str] = None
    fundamentals: Fundamentals = Fundamentals()
    analyst: AnalystSentiment = AnalystSentiment()
    catalysts: Catalysts = Catalysts()
    volatility: Volatility = Volatility()
    news: List[NewsItem] = []
    # provenance (docs/trades-architecture.md §1a) — the model IS the snapshot the caller persists
    fetched_at: Optional[str] = None
    sources: List[str] = []
