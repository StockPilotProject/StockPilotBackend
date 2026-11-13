from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional
import re
from app.auth import get_current_user_id
from app.config import LLM
from app.agents.analyst_narrative import run_analyst_narrative
from app.services.youtube_monitor import channel_exists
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


# Accepted YouTube identifier shapes. These are the only values that may be
# turned into an outbound YouTube Data API call — anything else is rejected
# with a 400 before we ever contact the shared API key, so an authenticated
# customer cannot drive the `q` parameter of a 100-quota-unit `search.list`
# call via a crafted handle. See the "last resort" branch removed from
# app/services/youtube_monitor._resolve_channel_id.
_YT_HANDLE_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
_YT_CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")
_YT_USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,30}$")


def _parse_handle(platform: str, raw: str) -> tuple[str, str]:
    """
    Given whatever the user typed (URL or handle), return (display_handle, channel_url).
    For YouTube: extracts @handle from a full URL so we store the clean name.

    Validates the extracted handle / channel-id against a strict charset so
    the value is safe to pass to `_resolve_channel_id` without opening a
    user-controlled search path. Raises HTTPException(400) when the input
    does not match any supported YouTube identifier shape.
    """
    import re
    raw = raw.strip()
    if platform == "youtube":
        m = re.search(r"youtube\.com/@([A-Za-z0-9_.-]+)", raw)
        if m:
            handle = m.group(1)
            if not _YT_HANDLE_RE.match(handle):
                raise HTTPException(status_code=400, detail="Invalid YouTube handle.")
            return handle, f"https://www.youtube.com/@{handle}"
        m = re.search(r"youtube\.com/channel/([A-Za-z0-9_-]+)", raw)
        if m:
            channel_id = m.group(1)
            if not _YT_CHANNEL_ID_RE.match(channel_id):
                raise HTTPException(status_code=400, detail="Invalid YouTube channel id.")
            return channel_id, f"https://www.youtube.com/channel/{channel_id}"
        m = re.search(r"youtube\.com/user/([A-Za-z0-9_-]+)", raw)
        if m:
            username = m.group(1)
            if not _YT_USERNAME_RE.match(username):
                raise HTTPException(status_code=400, detail="Invalid YouTube username.")
            return username, f"https://www.youtube.com/user/{username}"
        # Already a plain handle like "@SRxTrades" or "SRxTrades" — or a
        # channel id like "UCxxxxxxxxxxxxxxxxxxxxxx".
        candidate = raw.lstrip("@")
        if _YT_CHANNEL_ID_RE.match(candidate):
            return candidate, f"https://www.youtube.com/channel/{candidate}"
        if _YT_HANDLE_RE.match(candidate):
            return candidate, f"https://www.youtube.com/@{candidate}"
        raise HTTPException(
            status_code=400,
            detail=(
                "Invalid YouTube handle. Use a @handle (3-30 chars, letters, "
                "digits, '.', '_' or '-'), a channel id (UC… , 24 chars), or a "
                "full youtube.com URL."
            ),
        )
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


# ---------------- Analyst digest ----------------
@router.get("/analyst-digest")
def analyst_digest(
    analyst: Optional[str] = None,
    limit: int = 30,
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
def analyst_digest_narrative(analyst: str, user_id: str = Depends(get_current_user_id)):
    """Explicit opt-in narrative for 'give me detail on analyst X' requests. Takes the
    same DB-filtered facts/strategies as the structured digest and asks the LLM to
    write a grounded breakdown — the structured digest itself stays LLM-free."""
    facts = store.get_all_analyst_facts(user_id, limit=50, analyst_handle=analyst)
    strategies = store.get_analyst_strategies(user_id, limit=40, analyst_handle=analyst)
    narrative = run_analyst_narrative(LLM, analyst, facts, strategies)
    return AnalystNarrativeResponse(narrative=narrative)
