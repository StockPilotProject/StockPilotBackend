from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import Optional
from app.auth import get_current_user_id
from app import store

router = APIRouter()


# ---------------- Holdings ----------------
class HoldingIn(BaseModel):
    ticker: str
    shares: float
    avg_cost: Optional[float] = None


@router.get("/holdings")
def list_holdings(user_id: str = Depends(get_current_user_id)):
    return {"holdings": store.get_holdings(user_id)}


@router.post("/holdings")
def add_holding(body: HoldingIn, user_id: str = Depends(get_current_user_id)):
    saved = store.upsert_holding(
        user_id, body.ticker.upper().strip(), body.shares, body.avg_cost
    )
    return {"holding": saved}


@router.delete("/holdings/{ticker}")
def remove_holding(ticker: str, user_id: str = Depends(get_current_user_id)):
    store.delete_holding(user_id, ticker.upper().strip())
    return {"deleted": ticker}


# ---------------- Analysts ----------------
class AnalystIn(BaseModel):
    platform: str
    handle: str
    url: Optional[str] = None


@router.get("/analysts")
def list_analysts(user_id: str = Depends(get_current_user_id)):
    return {"analysts": store.get_analysts(user_id)}


@router.post("/analysts")
def add_analyst(body: AnalystIn, user_id: str = Depends(get_current_user_id)):
    saved = store.add_analyst(user_id, body.platform, body.handle.strip(), body.url)
    return {"analyst": saved}


@router.delete("/analysts/{analyst_id}")
def remove_analyst(analyst_id: str, user_id: str = Depends(get_current_user_id)):
    store.delete_analyst(user_id, analyst_id)
    return {"deleted": analyst_id}


# ---------------- Evaluations ----------------
@router.get("/evaluations")
def list_evaluations(limit: int = 20, user_id: str = Depends(get_current_user_id)):
    return {"evaluations": store.get_recent_evaluations(user_id, limit)}
