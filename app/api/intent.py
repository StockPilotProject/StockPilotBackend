import re
import logging
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import List, Optional
from app.config import LLM
from app.auth import get_current_user_id
from app.agents.router import route
from app.agents.answer_agent import run_answer
from app.agents.research_agent import run_research
from app.agents.market_brief import run_market_brief
from app import store

logger = logging.getLogger(__name__)
router = APIRouter()

# Matches the ANSWER(b) market-wide examples in router.py's ROUTER_SYSTEM prompt —
# kept as a second-tier check here (same pattern as the evaluate->research split
# below) rather than a new router intent, so router.py's schema stays untouched.
_MARKET_BRIEF_RE = re.compile(
    r"why is the market|how (?:is|are) (?:the )?(?:market|stocks?) doing|"
    r"market (?:red|green|up|down|brief\w*)|summarize (?:stock |market )?news|"
    r"top stocks|biggest (?:gainers?|losers?)|most active|major indexe?s|"
    r"brief (?:on|me on) (?:the )?(?:major )?indexe?s",
    re.IGNORECASE,
)


class HistoryItem(BaseModel):
    role: str
    text: str


class RouteRequest(BaseModel):
    message: str
    state: dict = {}
    history: List[HistoryItem] = []


class RouteResponse(BaseModel):
    intent: str
    ticker: Optional[str] = None
    period: str = "6mo"
    tickers: List[str] = []
    focus_ticker: Optional[str] = None


class AnswerResponse(BaseModel):
    answer: str


class MarketBriefResponse(BaseModel):
    indexes: List[dict]
    news: List[dict]
    movers: List[dict]
    key_callouts: List[str]
    earnings: List[dict]


@router.post("/route", response_model=RouteResponse)
def route_message(req: RouteRequest, user_id: str = Depends(get_current_user_id)):
    portfolio_tickers = [h["ticker"] for h in store.get_holdings(user_id)]
    portfolio_set = set(portfolio_tickers)

    result = route(LLM, req.message, req.state, portfolio_tickers)

    # Expand portfolio sentinel
    if result.get("tickers") == ["ALL_PORTFOLIO"]:
        result["tickers"] = portfolio_tickers

    # Detect research intent: user asked to evaluate a stock they don't own
    if result.get("intent") == "evaluate" and result.get("tickers"):
        outside = [t for t in result["tickers"] if t not in portfolio_set]
        if outside and len(outside) == len(result["tickers"]):
            # All tickers are outside portfolio → research mode
            result["intent"] = "research"

    # Detect market_brief: a market-wide "answer" question (no specific ticker) about
    # indexes/movers/general market news — gets a structured card instead of prose.
    if (
        result.get("intent") == "answer"
        and not result.get("ticker")
        and _MARKET_BRIEF_RE.search(req.message)
    ):
        result["intent"] = "market_brief"

    return RouteResponse(**result)


@router.post("/answer", response_model=AnswerResponse)
def answer_message(req: RouteRequest, user_id: str = Depends(get_current_user_id)):
    logger.info("answer | user=%s msg=%s", user_id[:8], req.message[:80])
    history = [h.model_dump() for h in req.history]
    try:
        answer = run_answer(LLM, req.message, history, user_id=user_id)
    except Exception as e:
        logger.error("answer | run_answer raised: %s", e, exc_info=True)
        raise
    return AnswerResponse(answer=answer)


@router.post("/research", response_model=AnswerResponse)
def research_message(req: RouteRequest, user_id: str = Depends(get_current_user_id)):
    logger.info("research | user=%s tickers=%s", user_id[:8], req.state.get("tickers"))
    tickers = req.state.get("tickers") or []
    try:
        answer = run_research(LLM, req.message, tickers, user_id=user_id)
    except Exception as e:
        logger.error("research | run_research raised: %s", e, exc_info=True)
        raise
    return AnswerResponse(answer=answer)


@router.post("/market-brief", response_model=MarketBriefResponse)
def market_brief_message(req: RouteRequest, user_id: str = Depends(get_current_user_id)):
    logger.info("market_brief | user=%s msg=%s", user_id[:8], req.message[:80])
    try:
        result = run_market_brief(LLM, req.message)
    except Exception as e:
        logger.error("market_brief | run_market_brief raised: %s", e, exc_info=True)
        raise
    return MarketBriefResponse(**result)
