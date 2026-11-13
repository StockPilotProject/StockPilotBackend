import logging
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from typing import List, Optional
from app.config import LLM
from app.auth import get_current_user_id
from app.agents.router import route
from app.agents.answer_agent import run_answer
from app.agents.research_agent import run_research
from app.agents.market_brief import run_market_brief
from app.models.analysis import AnalysisResult
from app import store, config
from app.tools.options_board import wants_options_board, fetch_options_boards, format_options_boards
from app.limits import (
    MAX_CONTEXT_LENGTH,
    MAX_HISTORY_ITEMS,
    MAX_HISTORY_TEXT_LENGTH,
    MAX_TICKERS_PER_REQUEST,
    normalize_tickers,
)
logger = logging.getLogger(__name__)
router = APIRouter()


class HistoryItem(BaseModel):
    role: str = Field(..., max_length=16)
    text: str = Field(..., max_length=MAX_HISTORY_TEXT_LENGTH)


class RouteRequest(BaseModel):
    # Free-text user message. Capped to protect the agent system prompt /
    # token budget and to bound work per request (CWE-770).
    message: str = Field(..., max_length=MAX_CONTEXT_LENGTH)
    state: dict = {}
    # History is also bounded in both count and per-item length; the agent
    # loops additionally slice to the last 8 (see run_research/run_answer).
    history: List[HistoryItem] = Field(default_factory=list, max_length=MAX_HISTORY_ITEMS)
    # Attacker-controlled ticker list is capped at the request layer; the
    # agents additionally re-normalise (see run_research).
    tickers: List[str] = Field(default_factory=list, max_length=MAX_TICKERS_PER_REQUEST)
    expiration_date: Optional[str] = Field(default=None, max_length=32)


class RouteResponse(BaseModel):
    intent: str
    ticker: Optional[str] = None
    period: str = "6mo"
    tickers: List[str] = []
    focus_ticker: Optional[str] = None
    expiration_date: Optional[str] = None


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

    # Personal, account-gated options-insights short-circuit (app/tools/options_board.py):
    # route straight to /answer, which returns the template-rendered board with no LLM
    # prose, instead of running a full stock evaluation the user didn't ask for.
    if (
        config.is_trades_user(user_id)
        and result.get("intent") in ("evaluate", "research")
        and wants_options_board(req.message)
    ):
        result["intent"] = "answer"

    return RouteResponse(**result)


@router.post("/answer", response_model=AnswerResponse)
def answer_message(req: RouteRequest, user_id: str = Depends(get_current_user_id)):
    logger.info("answer | user=%s msg=%s", user_id[:8], req.message[:80])

    # Normalise/clip tickers defensively before any downstream fan-out.
    tickers = normalize_tickers(req.tickers)

    if config.is_trades_user(user_id) and wants_options_board(req.message) and tickers:
        boards, truncated = fetch_options_boards(user_id, tickers, requested_expiration=req.expiration_date)
        return AnswerResponse(answer=format_options_boards(boards, truncated))

    history = [h.model_dump() for h in req.history]
    try:
        answer = run_answer(LLM, req.message, history, user_id=user_id)
    except Exception as e:
        logger.error("answer | run_answer raised: %s", e, exc_info=True)
        raise
    return AnswerResponse(answer=answer)


class ResearchResponse(BaseModel):
    results: List[AnalysisResult] = []


@router.post("/research", response_model=ResearchResponse)
def research_message(req: RouteRequest, user_id: str = Depends(get_current_user_id)):
    logger.info("research | user=%s tickers=%s", user_id[:8], req.tickers)
    tickers = normalize_tickers(req.tickers)
    history = [h.model_dump() for h in req.history]
    try:
        results = run_research(LLM, req.message, tickers, history=history, user_id=user_id)
    except Exception as e:
        logger.error("research | run_research raised: %s", e, exc_info=True)
        raise
    return ResearchResponse(results=results)


@router.post("/market-brief", response_model=MarketBriefResponse)
def market_brief_message(req: RouteRequest, user_id: str = Depends(get_current_user_id)):
    logger.info("market_brief | user=%s msg=%s", user_id[:8], req.message[:80])
    try:
        result = run_market_brief(LLM, req.message)
    except Exception as e:
        logger.error("market_brief | run_market_brief raised: %s", e, exc_info=True)
        raise
    return MarketBriefResponse(**result)
