from fastapi import APIRouter
from pydantic import BaseModel
from typing import List, Optional
from app.config import LLM
from app.graph.graph import build_graph
from app.models.portfolio import Portfolio
from app.models.evaluation import EvaluationReport

router = APIRouter()
graph = build_graph(LLM)


class ChatRequest(BaseModel):
    user_id: str
    context: str
    portfolio: Portfolio


class ChatResponse(BaseModel):
    report: EvaluationReport
    invalid_tickers: List[str] = []
    youtube_source: Optional[str] = None


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    result = await graph.ainvoke({
        "user_id": req.user_id,
        "portfolio": req.portfolio,
        "context": req.context,
        "youtube_source": None,
        "tickers_of_interest": [],
        "market_data": [],
        "evaluations": [],
        "invalid_tickers": [],
        "messages": [],
    })

    report = EvaluationReport(
        user_id=req.user_id,
        context=result["context"],  # use the (possibly summarized) context
        evaluations=result["evaluations"],
    )
    return ChatResponse(
        report=report,
        invalid_tickers=result.get("invalid_tickers", []),
        youtube_source=result.get("youtube_source"),
    )
