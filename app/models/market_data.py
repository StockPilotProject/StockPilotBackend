from pydantic import BaseModel
from typing import Optional, List


class NewsHeadline(BaseModel):
    title: str
    publisher: Optional[str] = None


class MarketData(BaseModel):
    ticker: str
    name: Optional[str] = None
    current_price: Optional[float] = None
    pe_ratio: Optional[float] = None
    week_52_high: Optional[float] = None
    week_52_low: Optional[float] = None
    market_cap: Optional[float] = None
    recent_headlines: List[NewsHeadline] = []
    valid: bool = True  # False if ticker not found
