"""
All Supabase data operations, scoped to a verified user_id.
Uses the service-role client (bypasses RLS) — callers MUST pass a user_id
that came from a verified token (see app/auth.py).
"""
from app.supa import service_client


# ---------------- Holdings ----------------
def get_holdings(user_id: str) -> list[dict]:
    res = service_client().table("holdings").select(
        "ticker, shares, avg_cost, source"
    ).eq("user_id", user_id).order("created_at").execute()
    return res.data or []


def upsert_holding(user_id: str, ticker: str, shares: float, avg_cost: float | None) -> dict:
    res = service_client().table("holdings").upsert(
        {
            "user_id": user_id,
            "ticker": ticker,
            "shares": shares,
            "avg_cost": avg_cost,
            "source": "manual",
        },
        on_conflict="user_id,ticker,source",
    ).execute()
    return res.data[0] if res.data else {}


def delete_holding(user_id: str, ticker: str) -> None:
    # Only ever delete the manual row; broker rows are managed by sync.
    service_client().table("holdings").delete().eq(
        "user_id", user_id
    ).eq("ticker", ticker).eq("source", "manual").execute()


# ---------------- Analyst sources ----------------
def get_analysts(user_id: str) -> list[dict]:
    res = service_client().table("analyst_sources").select(
        "id, platform, handle, url, created_at"
    ).eq("user_id", user_id).order("created_at").execute()
    return res.data or []


def add_analyst(user_id: str, platform: str, handle: str, url: str | None) -> dict:
    res = service_client().table("analyst_sources").insert(
        {"user_id": user_id, "platform": platform, "handle": handle, "url": url}
    ).execute()
    return res.data[0] if res.data else {}


def delete_analyst(user_id: str, analyst_id: str) -> None:
    service_client().table("analyst_sources").delete().eq(
        "user_id", user_id
    ).eq("id", analyst_id).execute()


# ---------------- Evaluations ----------------
def save_evaluations(user_id: str, evaluations: list, context: str, youtube_source: str | None) -> None:
    if not evaluations:
        return
    rows = [
        {
            "user_id": user_id,
            "ticker": ev.ticker,
            "stance": ev.stance,
            "signal": ev.signal,
            "reasoning": ev.reasoning,
            "confidence": ev.confidence,
            "source": ev.source,
            "context": context,
            "youtube_source": youtube_source,
            "generated_at": ev.generated_at.isoformat() if hasattr(ev.generated_at, "isoformat") else ev.generated_at,
        }
        for ev in evaluations
    ]
    service_client().table("evaluations").insert(rows).execute()


def get_recent_evaluations(user_id: str, limit: int = 20) -> list[dict]:
    res = service_client().table("evaluations").select(
        "ticker, stance, signal, reasoning, confidence, source, youtube_source, generated_at"
    ).eq("user_id", user_id).order("generated_at", desc=True).limit(limit).execute()
    return res.data or []
