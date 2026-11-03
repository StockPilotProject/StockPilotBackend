import logging
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.auth import get_current_user_id
from app.config import LLM
from app.agents.analyst_narrative import run_analyst_narrative
from app.services.youtube_monitor import channel_exists
from app import store

logger = logging.getLogger(__name__)
router = APIRouter()

AnalystPlatform = Literal["youtube", "twitter", "instagram"]


def _store_call(fn, *args, not_found_msg: str = "Resource not found", **kwargs):
    """Invoke a store function and translate backend/db errors into clean
    HTTP responses so raw PostgREST/Postgres text never reaches the client.
    Validation-shaped failures become 400; a missing row surfaces as 404.
    The original exception is logged for operators.
    """
    try:
        return fn(*args, **kwargs)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - storage layer raises many types
        logger.exception("Storage call %s failed", getattr(fn, "__name__", "<fn>"))
        msg = str(exc).lower()
        if "not found" in msg or "no rows" in msg:
            raise HTTPException(status_code=404, detail=not_found_msg) from exc
        raise HTTPException(status_code=400, detail="Invalid request") from exc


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
    platform: AnalystPlatform
    handle: str = Field(..., min_length=1, max_length=200)
    url: Optional[str] = Field(default=None, max_length=2048)

    @field_validator("platform", mode="before")
    @classmethod
    def _normalise_platform(cls, v):
        # Normalise case before Literal validation so e.g. "YouTube" is
        # accepted and routed to the youtube-specific channel_exists check
        # instead of silently bypassing it.
        if isinstance(v, str):
            return v.strip().lower()
        return v

    @field_validator("url")
    @classmethod
    def _check_url_scheme(cls, v):
        if v is None:
            return v
        v = v.strip()
        if not v:
            return None
        if not (v.startswith("http://") or v.startswith("https://")):
            raise ValueError("url must be an http(s) URL")
        return v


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
    if body.platform == "youtube" and not channel_exists(url):
        raise HTTPException(
            status_code=400,
            detail=f"Analyst @{handle} not found on YouTube. Check the handle and try again.",
        )
    saved = _store_call(
        store.add_analyst, user_id, body.platform, handle, url,
        not_found_msg="Analyst not found",
    )
    return {"analyst": saved}


@router.delete("/analysts/{analyst_id}")
def remove_analyst(analyst_id: uuid.UUID, user_id: str = Depends(get_current_user_id)):
    _store_call(
        store.delete_analyst, user_id, str(analyst_id),
        not_found_msg="Analyst not found",
    )
    return {"deleted": str(analyst_id)}


# ---------------- Evaluations ----------------
@router.get("/evaluations")
def list_evaluations(
    limit: int = Query(default=20, ge=1, le=100),
    user_id: str = Depends(get_current_user_id),
):
    return {"evaluations": _store_call(store.get_recent_evaluations, user_id, limit)}


# ---------------- Analyst digest ----------------
@router.get("/analyst-digest")
def analyst_digest(
    analyst: Optional[str] = Query(default=None, max_length=200),
    limit: int = Query(default=30, ge=1, le=100),
    user_id: str = Depends(get_current_user_id),
):
    """Structured 'what did my analysts say' data — grouped by analyst,
    each with their recent stock claims and any strategies/frameworks they
    teach. Used instead of free-text LLM prose for this intent.

    When `analyst` is given, fetches a wider, DB-filtered page scoped to
    that analyst (up to 50 facts / 40 strategies) so a single-analyst
    "detail" request isn't starved by other analysts' more recent activity
    filling up the default overview `limit`. The general overview (no
    `analyst` filter) is a weekly check-in: facts are restricted to the
    last 7 days, and any followed analyst with nothing new in that window
    still appears with `no_new_videos: true` rather than silently vanishing
    or showing stale claims from months ago.
    """
    name_filter = analyst.lower() if analyst else None
    if analyst:
        facts = store.get_all_analyst_facts(user_id, limit=50, analyst_handle=analyst)
        strategies = store.get_analyst_strategies(user_id, limit=40, analyst_handle=analyst)
    else:
        facts = store.get_all_analyst_facts(user_id, limit=limit, since_days=7)
        strategies = store.get_analyst_strategies(user_id, limit=20)

    grouped: dict[str, dict] = {}

    def _bucket(handle: str, platform: str) -> dict:
        return grouped.setdefault(
            handle, {"handle": handle, "platform": platform, "facts": [], "strategies": [], "no_new_videos": False}
        )

    for f in facts:
        src = f.get("analyst_sources") or {}
        handle = src.get("handle") or "Unknown"
        if name_filter and handle.lower() != name_filter:
            continue
        _bucket(handle, src.get("platform", ""))["facts"].append({
            "ticker": f["ticker"],
            "claim": f["claim"],
            "claim_type": f.get("claim_type", "neutral"),
            "published_at": f.get("published_at"),
            "video_title": f.get("video_title"),
            "source_url": f.get("source_url"),
        })

    for s in strategies:
        handle = s.get("analyst_handle") or "Unknown"
        if name_filter and handle.lower() != name_filter:
            continue
        _bucket(handle, "youtube")["strategies"].append({
            "name": s["name"],
            "description": s.get("description", ""),
            "signal": s.get("signal", ""),
        })

    # Overview mode: surface followed analysts with zero facts in the last 7
    # days too, so "what did my analysts say" can say "nothing new" instead
    # of just omitting them.
    if not analyst:
        for a in store.get_analysts(user_id):
            handle = a.get("handle") or "Unknown"
            bucket = _bucket(handle, a.get("platform", ""))
            if not bucket["facts"]:
                bucket["no_new_videos"] = True

    return {"analysts": list(grouped.values())}


class AnalystNarrativeResponse(BaseModel):
    narrative: str


@router.get("/analyst-digest/narrative", response_model=AnalystNarrativeResponse)
def analyst_digest_narrative(
    analyst: str = Query(..., min_length=1, max_length=200),
    user_id: str = Depends(get_current_user_id),
):
    """Explicit opt-in narrative for 'give me detail on analyst X' requests. Takes the
    same DB-filtered facts/strategies as the structured digest and asks the LLM to
    write a grounded breakdown — the structured digest itself stays LLM-free."""
    facts = store.get_all_analyst_facts(user_id, limit=50, analyst_handle=analyst)
    strategies = store.get_analyst_strategies(user_id, limit=40, analyst_handle=analyst)
    narrative = run_analyst_narrative(LLM, analyst, facts, strategies)
    return AnalystNarrativeResponse(narrative=narrative)
