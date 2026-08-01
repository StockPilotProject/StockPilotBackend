"""
OptionsBoard — a filtered/sorted slice of one underlying's option chain for
one expiration, sourced live from Robinhood.

Personal, account-gated feature (docs/trades-execution-design.md). This is a
data listing, not a recommendation — no verdict/stance field, consistent
with the product's "we evaluate, we don't recommend" principle.
"""
from pydantic import BaseModel
from typing import Optional, List, Literal


class OptionContractSummary(BaseModel):
    contract_type: Literal["call", "put"]
    strike: float
    expiration: str          # ISO date
    open_interest: int
    volume: int
    bid: Optional[float] = None
    ask: Optional[float] = None
    last: Optional[float] = None   # Robinhood's mark_price (fair-value midpoint)


class OptionsBoard(BaseModel):
    ticker: str
    valid: bool = True
    message: Optional[str] = None   # set when valid=False, or a "no matches" note
    expiration: Optional[str] = None
    requested_expiration: Optional[str] = None  # what the user asked for, if anything;
                                                 # differs from `expiration` when that
                                                 # exact date wasn't listed (weekend/holiday)
    contracts: List[OptionContractSummary] = []
    fetched_at: Optional[str] = None
    sources: List[str] = ["robinhood"]
