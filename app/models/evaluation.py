from pydantic import BaseModel
from typing import Literal, Optional
from datetime import datetime


class StockEvaluation(BaseModel):
    ticker: str
    source: str
    signal: str
    stance: Literal["Hold", "Sell", "Buy More"]
    reasoning: str
    confidence: Literal["low", "medium", "high"]
    generated_at: datetime = datetime.utcnow()


class EvaluationReport(BaseModel):
    user_id: str
    context: str
    evaluations: list[StockEvaluation]
    generated_at: datetime = datetime.utcnow()
