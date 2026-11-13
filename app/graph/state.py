from typing import Any, List, Optional
from langgraph.graph import MessagesState
from app.models.portfolio import Portfolio
from app.models.analysis import AnalysisResult
from app.models.market_data import MarketData


class AgentState(MessagesState):
    """Shared state passed between all nodes in the StockPilot graph."""
    user_id: str
    portfolio: Optional[Portfolio]
    context: str                          # user-provided context (text or YouTube summary)
    youtube_source: Optional[str]         # original YouTube URL if context came from a video
    tickers_of_interest: List[str]        # tickers identified as relevant to the context
    market_data: List[MarketData]         # live market data fetched per ticker
    evaluations: List[AnalysisResult]     # accumulated per-stock evaluations
    invalid_tickers: List[str]            # tickers that failed yfinance lookup
    hops: int                             # tool-calling loop counter (bounded)
    _tools: Optional[List[Any]]           # user-scoped tool list (set by context_agent)
    _tool_calls_used: int                 # per-request tool-call fan-out counter (bounded)
    _tool_call_cache: dict                # (name, args_json) -> cached tool output within one request
