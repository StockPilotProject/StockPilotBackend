import re
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from typing import List, Optional
from app.config import LLM
from app.graph.graph import build_graph
from app.models.portfolio import Portfolio, Holding
from app.models.analysis import EvaluationReport
from app.auth import get_current_user_id
from app import store
from app.limits import (
    MAX_CONTEXT_LENGTH,
    MAX_TICKERS_PER_REQUEST,
    normalize_tickers,
)

router = APIRouter()
graph = build_graph(LLM)

_YT_URL = re.compile(r"https?://(?:www\.)?(?:youtube\.com|youtu\.be)\S+")


class ChatRequest(BaseModel):
    # Free-text evaluation context (transcript summary, user prompt, etc.).
    # Bounded to protect the system prompt / token budget and the persisted
    # evaluation rows (store.save_evaluations stores one copy per row).
    context: str = Field(..., max_length=MAX_CONTEXT_LENGTH)
    # Optional: scope the evaluation to these tickers (from the intent router).
    # When provided, the orchestrator's ticker-selection LLM call is skipped.
    # Capped and format-validated here so a client cannot inflate agent fan-out
    # by passing an arbitrarily long or malformed symbol list (CWE-770).
    tickers: Optional[List[str]] = Field(
        default=None,
        max_length=MAX_TICKERS_PER_REQUEST,
    )


class ChatResponse(BaseModel):
    report: EvaluationReport
    invalid_tickers: List[str] = []
    youtube_source: Optional[str] = None


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, user_id: str = Depends(get_current_user_id)):
    # Backend loads the user's portfolio — frontend only sends the context.
    holdings_rows = store.get_holdings(user_id)
    portfolio = Portfolio(
        user_id=user_id,
        holdings=[
            Holding(ticker=h["ticker"], shares=h["shares"], avg_cost=h.get("avg_cost"))
            for h in holdings_rows
        ],
    )

    # Scope the evaluation to the router-supplied tickers. We do NOT restrict to
    # held tickers — if the user explicitly asks to evaluate a stock they don't own
    # (e.g. "evaluate AAPL"), we still evaluate it. Validate symbol shape and clip
    # to MAX_TICKERS_PER_REQUEST so an abusive client cannot drive agent fan-out
    # across hundreds of tickers (the pydantic max_length above is defence-in-depth;
    # this also drops malformed symbols before they reach yfinance).
    preset = normalize_tickers(req.tickers)

    yt_match = _YT_URL.search(req.context)
    youtube_source = yt_match.group(0) if yt_match else None

    result = await graph.ainvoke({
        "user_id": user_id,
        "portfolio": portfolio,
        "context": req.context,
        "youtube_source": youtube_source,
        "tickers_of_interest": preset,
        "market_data": [],
        "evaluations": [],
        "invalid_tickers": [],
        "messages": [],
        "hops": 0,
    })

    report = EvaluationReport(
        user_id=user_id,
        context=req.context,
        evaluations=result["evaluations"],
    )

    # Persist evaluation history server-side.
    store.save_evaluations(
        user_id,
        result["evaluations"],
        context=req.context,
        youtube_source=youtube_source,
    )

    return ChatResponse(
        report=report,
        invalid_tickers=result.get("invalid_tickers", []),
        youtube_source=youtube_source,
    )
