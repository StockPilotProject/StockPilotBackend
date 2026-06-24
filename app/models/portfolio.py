from pydantic import BaseModel
from typing import List, Optional


class Holding(BaseModel):
    ticker: str
    shares: float
    avg_cost: Optional[float] = None


class Portfolio(BaseModel):
    user_id: str
    holdings: List[Holding]

    def tickers(self) -> List[str]:
        return [h.ticker for h in self.holdings]
