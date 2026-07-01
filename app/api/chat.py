import re
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import List, Optional
from app.config import LLM
from app.graph.graph import build_graph
from app.models.portfolio import Portfolio, Holding
from app.models.evaluation import EvaluationReport
from app.auth import get_current_user_id
from app import store

router = APIRouter()
graph = build_graph(LLM)

_YT_URL = re.compile(r"https?://(?:www\.)?(?:youtube\.com|youtu\.be)\S+")


class ChatRequest(BaseModel):
    context: str
    # Optional: scope the evaluation to these tickers (from the intent router).
    # When provided, the orchestrator's ticker-selection LLM call is skipped.
    tickers: Optional[List[str]] = None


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

    # Scope the evaluation to the router-supplied tickers as-is. We do NOT restrict to
    # held tickers — if the user explicitly asks to evaluate a stock they don't own
    # (e.g. "evaluate AAPL"), we still evaluate it. The market-data tool validates tickers.
    preset = [t.upper() for t in (req.tickers or [])]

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
