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


def _parse_handle(platform: str, raw: str) -> tuple[str, str]:
    """
    Given whatever the user typed (URL or handle), return (display_handle, channel_url).
    For YouTube: extracts @handle from a full URL so we store the clean name.
    """
    import re
    raw = raw.strip()
    if platform == "youtube":
        m = re.search(r"youtube\.com/@([A-Za-z0-9_.-]+)", raw)
        if m:
            return m.group(1), raw          # "SRxTrades", full URL
        m = re.search(r"youtube\.com/(?:channel|user)/([A-Za-z0-9_-]+)", raw)
        if m:
            return m.group(1), raw
        # Already a plain handle like "@SRxTrades" or "SRxTrades"
        handle = raw.lstrip("@")
        url = f"https://www.youtube.com/@{handle}"
        return handle, url
    # Twitter / Instagram — strip leading @
    return raw.lstrip("@"), raw


@router.post("/analysts")
def add_analyst(body: AnalystIn, user_id: str = Depends(get_current_user_id)):
    handle, url = _parse_handle(body.platform, body.handle)
    saved = store.add_analyst(user_id, body.platform, handle, url)
    return {"analyst": saved}


@router.delete("/analysts/{analyst_id}")
def remove_analyst(analyst_id: str, user_id: str = Depends(get_current_user_id)):
    store.delete_analyst(user_id, analyst_id)
    return {"deleted": analyst_id}


# ---------------- Evaluations ----------------
@router.get("/evaluations")
def list_evaluations(limit: int = 20, user_id: str = Depends(get_current_user_id)):
    return {"evaluations": store.get_recent_evaluations(user_id, limit)}
