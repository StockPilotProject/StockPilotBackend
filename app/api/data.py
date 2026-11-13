from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Literal, Optional
import re
import threading
import time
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
# Allowed platforms are modelled as a Literal so unsupported values (which
# the DB check-constraint also rejects) never reach the sink.
AnalystPlatform = Literal["youtube", "twitter", "instagram"]

# Character allowlist for a bare YouTube handle. YouTube itself limits
# @handles to A-Z/a-z/0-9/._- within 3..30 chars; we allow up to 100 to
# cover channel-id / username slugs embedded in a URL without being lax
# enough for an attacker to steer the lookup into expensive branches.
_YOUTUBE_HANDLE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")

# Per-user cap on analyst rows. Prevents one tenant from creating thousands
# of analyst_sources rows, each of which later costs shared YouTube Data API
# quota on every sync run.
_MAX_ANALYSTS_PER_USER = 50

# Simple in-process rate limiter for POST /api/analysts. Each add-analyst
# call pre-flights the shared YouTube Data API, so an unthrottled loop from
# a single tenant can drain the project's daily quota in seconds. A single
# backend process per Cloud Run instance makes an in-process limiter a
# usable first line of defence; Cloud Run concurrency keeps the fan-out
# bounded. For multi-instance deployments, a shared store (Redis/Supabase)
# should back this — tracked as follow-up.
_RATE_LIMIT_WINDOW_SECONDS = 60
_RATE_LIMIT_MAX_PER_WINDOW = 10
_rate_lock = threading.Lock()
_rate_hits: dict[str, list[float]] = {}


def _rate_limit_check(user_id: str) -> None:
    """Raise HTTPException(429) if `user_id` has exceeded the add-analyst rate."""
    now = time.monotonic()
    cutoff = now - _RATE_LIMIT_WINDOW_SECONDS
    with _rate_lock:
        hits = [t for t in _rate_hits.get(user_id, ()) if t > cutoff]
        if len(hits) >= _RATE_LIMIT_MAX_PER_WINDOW:
            raise HTTPException(
                status_code=429,
                detail="Too many analyst additions. Please slow down and try again shortly.",
            )
        hits.append(now)
        _rate_hits[user_id] = hits


class AnalystIn(BaseModel):
    platform: AnalystPlatform
    handle: str = Field(..., min_length=1, max_length=200)
    url: Optional[str] = Field(default=None, max_length=500)


@router.get("/analysts")
def list_analysts(user_id: str = Depends(get_current_user_id)):
    return {"analysts": store.get_analysts(user_id)}


def _parse_handle(platform: str, raw: str) -> tuple[str, str]:
    """
    Given whatever the user typed (URL or handle), return (display_handle, channel_url).
    For YouTube: extracts @handle from a full URL so we store the clean name.

    Raises HTTPException(400) if the YouTube handle contains characters
    outside the YouTube-handle allowlist. Validating before we call
    channel_exists() is critical: an unconstrained handle flows into the
    YouTube Data API lookup URL, and an unparseable one would otherwise
    land in expensive fallback branches that burn shared project quota.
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
        if not _YOUTUBE_HANDLE_RE.match(handle):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Invalid YouTube handle. Use letters, digits, '.', '_' or '-' "
                    "(1–100 characters), e.g. '@SRxTrades'."
                ),
            )
        url = f"https://www.youtube.com/@{handle}"
        return handle, url
    # Twitter / Instagram — strip leading @
    return raw.lstrip("@"), raw


@router.post("/analysts")
def add_analyst(body: AnalystIn, user_id: str = Depends(get_current_user_id)):
    # Rate-limit before touching the shared YouTube Data API key.
    _rate_limit_check(user_id)

    # Per-account cap. Also prevents an unbounded number of analyst rows
    # from inflating every subsequent sync run's YouTube quota cost.
    if store.count_analysts(user_id) >= _MAX_ANALYSTS_PER_USER:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Analyst limit reached ({_MAX_ANALYSTS_PER_USER}). "
                "Remove an existing analyst before adding a new one."
            ),
        )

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
