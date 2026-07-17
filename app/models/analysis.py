from pydantic import BaseModel, Field
from typing import Literal, Optional, Any
from datetime import datetime


class AnalysisResult(BaseModel):
    """Unified output shape for both the evaluate flow (portfolio holdings) and the
    research flow (stocks the user doesn't own) — same template on the frontend
    (AnalysisCard), distinguished only by `kind` for the badge. Never a buy/sell verdict."""
    ticker: str
    kind: Literal["portfolio", "research"] = "portfolio"
    overview: str
    bull_case: str
    bear_case: str
    detailed_analysis: str = ""
    # Short interpretation of the current VIX regime + days-to-earnings — grounded only
    # in what we actually have (no single-name IV/Greeks sourced yet).
    volatility_summary: str = ""
    confidence: Literal["low", "medium", "high"] = "medium"
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    # Structured detail extracted from tool outputs — metrics/analyst_ratings/patterns/
    # analyst_facts/news, shared shape from app/agents/detail_extraction.py
    detail: Optional[dict[str, Any]] = None


class EvaluationReport(BaseModel):
    user_id: str
    context: str
    evaluations: list[AnalysisResult]
    generated_at: datetime = Field(default_factory=datetime.utcnow)
