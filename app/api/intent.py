from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import List, Optional
from app.config import LLM
from app.auth import get_current_user_id
from app.agents.router import route
from app.agents.answer_agent import run_answer
from app import store

router = APIRouter()


class HistoryItem(BaseModel):
    role: str
    text: str


class RouteRequest(BaseModel):
    message: str
    history: List[HistoryItem] = []


class RouteResponse(BaseModel):
    intent: str
    ticker: Optional[str] = None
    period: str = "6mo"
    tickers: List[str] = []


class AnswerResponse(BaseModel):
    answer: str


@router.post("/route", response_model=RouteResponse)
def route_message(req: RouteRequest, user_id: str = Depends(get_current_user_id)):
    portfolio_tickers = [h["ticker"] for h in store.get_holdings(user_id)]
    history = [h.model_dump() for h in req.history]
    result = route(LLM, req.message, history, portfolio_tickers)
    return RouteResponse(**result)


@router.post("/answer", response_model=AnswerResponse)
def answer_message(req: RouteRequest, user_id: str = Depends(get_current_user_id)):
    import logging as _logging
    _log = _logging.getLogger("app.api.intent")
    _log.info("answer endpoint | user=%s message=%s", user_id[:8], req.message[:80])
    history = [h.model_dump() for h in req.history]
    try:
        answer = run_answer(LLM, req.message, history, user_id=user_id)
    except Exception as e:
        _log.error("answer endpoint | run_answer raised: %s", e, exc_info=True)
        raise
    return AnswerResponse(answer=answer)
