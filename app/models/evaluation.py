from pydantic import BaseModel
from typing import Literal, Optional, Any
from datetime import datetime


class StockEvaluation(BaseModel):
    ticker: str
    source: str
    signal: str
    reasoning: str
    confidence: Literal["low", "medium", "high"]
    generated_at: datetime = datetime.utcnow()
    # Structured detail extracted from tool outputs — used in "full analysis" expand
    detail: Optional[dict[str, Any]] = None


class EvaluationReport(BaseModel):
    user_id: str
    context: str
    evaluations: list[StockEvaluation]
    generated_at: datetime = datetime.utcnow()
