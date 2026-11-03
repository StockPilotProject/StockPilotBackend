"""
All Supabase data operations, scoped to a verified user_id.
Uses the service-role client (bypasses RLS) — callers MUST pass a user_id
that came from a verified token (see app/auth.py).
"""
from datetime import datetime, timedelta, timezone
from app.supa import service_client


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------- Broker snapshots ----------------
def write_broker_snapshot(user_id: str, broker: str, holdings: list) -> list[dict]:
    """
    Replace a broker's holdings for a user with a fresh snapshot, and mark the
    broker connected. Holdings are `Holding`-like objects (ticker, shares, avg_cost).
    Used by both the mock connector and the Robinhood ephemeral-token flow.
    """
    sb = service_client()
    tag = f"broker:{broker}"

    sb.table("holdings").delete().eq("user_id", user_id).eq("source", tag).execute()

    rows = [
        {
            "user_id": user_id,
            "ticker": h.ticker,
            "shares": h.shares,
            "avg_cost": h.avg_cost,
            "source": tag,
        }
        for h in holdings
    ]
    if rows:
        sb.table("holdings").upsert(rows, on_conflict="user_id,ticker,source").execute()

    sb.table("connected_accounts").upsert(
        {"user_id": user_id, "broker": broker, "status": "connected", "last_synced": _now()},
        on_conflict="user_id,broker",
    ).execute()
    return rows


def get_connected_accounts(user_id: str) -> list[dict]:
    res = service_client().table("connected_accounts").select(
        "broker, status, last_synced"
    ).eq("user_id", user_id).execute()
    return res.data or []


def delete_broker(user_id: str, broker: str) -> None:
    sb = service_client()
    tag = f"broker:{broker}"
    sb.table("holdings").delete().eq("user_id", user_id).eq("source", tag).execute()
    sb.table("connected_accounts").delete().eq("user_id", user_id).eq("broker", broker).execute()


# ---------------- Broker credentials (encrypted refresh tokens) ----------------
# See app/broker_crypto.py — values here are already encrypted before they
# reach this module; store.py never encrypts/decrypts itself.

def save_broker_credential(user_id: str, broker: str, encrypted_refresh_token: str, scope: str | None) -> None:
    service_client().table("broker_credentials").upsert(
        {
            "user_id": user_id,
            "broker": broker,
            "encrypted_refresh_token": encrypted_refresh_token,
            "scope": scope,
        },
        on_conflict="user_id,broker",
    ).execute()


def get_broker_credential(user_id: str, broker: str) -> dict | None:
    res = service_client().table("broker_credentials").select(
        "encrypted_refresh_token, scope, created_at"
    ).eq("user_id", user_id).eq("broker", broker).limit(1).execute()
    return res.data[0] if res.data else None


def delete_broker_credential(user_id: str, broker: str) -> None:
    service_client().table("broker_credentials").delete().eq(
        "user_id", user_id
    ).eq("broker", broker).execute()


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
        "id, platform, handle, url, created_at, last_fetched"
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
            "overview": ev.overview,
            "bull_case": ev.bull_case,
            "bear_case": ev.bear_case,
            "detailed_analysis": ev.detailed_analysis,
            "confidence": ev.confidence,
            "context": context,
            "youtube_source": youtube_source,
            "generated_at": ev.generated_at.isoformat() if hasattr(ev.generated_at, "isoformat") else ev.generated_at,
        }
        for ev in evaluations
    ]
    service_client().table("evaluations").insert(rows).execute()


# ---------------- Ingestion / fact ledger ----------------

def get_analysts_for_sync(user_id: str) -> list[dict]:
    """Return YouTube analysts for a user with their last_fetched timestamp."""
    res = service_client().table("analyst_sources").select(
        "id, handle, url, platform, last_fetched"
    ).eq("user_id", user_id).eq("platform", "youtube").execute()
    return res.data or []


def is_video_ingested(analyst_id: str, video_id: str) -> bool:
    res = service_client().table("ingested_videos").select("id").eq(
        "analyst_id", analyst_id
    ).eq("video_id", video_id).limit(1).execute()
    return bool(res.data)


def mark_video_ingested(analyst_id: str, video: dict) -> None:
    service_client().table("ingested_videos").insert({
        "analyst_id": analyst_id,
        "video_id": video["video_id"],
        "video_url": video["video_url"],
        "video_title": video.get("title", ""),
        "published_at": video["published_at"].isoformat() if video.get("published_at") else None,
    }).execute()


def save_facts(user_id: str, analyst_id: str, facts: list[dict], video: dict) -> int:
    """Insert fact_ledger rows. Returns count inserted."""
    if not facts:
        return 0
    rows = []
    for f in facts:
        ticker = (f.get("ticker") or "").upper().strip()
        if not ticker or not f.get("claim"):
            continue
        rows.append({
            "user_id": user_id,
            "analyst_id": analyst_id,
            "ticker": ticker,
            "claim": f["claim"],
            "claim_type": f.get("claim_type", "neutral"),
            "source_url": video["video_url"],
            "video_title": video.get("title", ""),
            "published_at": video["published_at"].isoformat() if video.get("published_at") else None,
        })
    if not rows:
        return 0
    # Deduplicate within this batch — LLM can extract the same fact twice.
    # PostgreSQL upsert errors if two rows in the same batch share the conflict key.
    seen = set()
    unique_rows = []
    for r in rows:
        key = (r["analyst_id"], r["source_url"], r["ticker"])
        if key not in seen:
            seen.add(key)
            unique_rows.append(r)
    service_client().table("fact_ledger").upsert(
        unique_rows, on_conflict="analyst_id,source_url,ticker"
    ).execute()
    return len(unique_rows)


def save_analyst_strategy(user_id: str, analyst_id: str, strategy: dict, video: dict) -> None:
    """Upsert an analyst-sourced strategy for a specific (user, analyst) pair.

    IMPORTANT: the conflict target is scoped to (user_id, analyst_id, name) so
    that one tenant's ingestion can never overwrite another tenant's row or the
    built-in (user_id IS NULL AND analyst_id IS NULL) seed rows. See migration
    009_strategies_tenant_scoped.sql for the matching partial unique indexes.
    """
    service_client().table("strategies").upsert({
        "name": strategy["name"],
        "category": "single",  # analyst strategies default to single; can be overridden
        "candle_count": 1,
        "signal": strategy.get("signal", "neutral"),
        "pattern_type": strategy.get("pattern_type", "reversal"),
        "description": strategy.get("description", ""),
        "interpretation": strategy.get("description", ""),
        "stance_hint": strategy.get("stance_hint", "watch"),
        "reliability": strategy.get("reliability", "medium"),
        "analyst_id": analyst_id,
        "source_url": video["video_url"],
        "user_id": user_id,
    }, on_conflict="user_id,analyst_id,name").execute()


def update_analyst_last_fetched(analyst_id: str, at: datetime | None = None) -> None:
    """Advance the sync cursor. Pass `at` explicitly to cap it at an earlier point
    (e.g. a video still awaiting captions) instead of always jumping to now —
    otherwise the next sync's publishedAfter filter would skip past it forever."""
    service_client().table("analyst_sources").update(
        {"last_fetched": (at.isoformat() if at else _now())}
    ).eq("id", analyst_id).execute()


def get_analyst_strategies(user_id: str, limit: int = 20, analyst_handle: str | None = None) -> list[dict]:
    """Fetch strategies ingested from this user's followed analysts (non-built-in rows).

    When analyst_handle is given, filters at the DB level (via the joined
    analyst_sources table) instead of fetching the global-limit page and
    filtering client-side — otherwise a specific analyst's older strategies
    can fall outside the default `limit` before the filter is even applied.
    """
    q = service_client().table("strategies").select(
        "name, description, signal, stance_hint, source_url, "
        "analyst_sources!inner(handle)"
    ).eq("user_id", user_id).not_.is_("analyst_id", "null")
    if analyst_handle:
        q = q.eq("analyst_sources.handle", analyst_handle)
    res = q.order("created_at", desc=True).limit(limit).execute()
    rows = []
    for r in (res.data or []):
        rows.append({
            **r,
            "analyst_handle": (r.get("analyst_sources") or {}).get("handle", "unknown"),
        })
    return rows


def get_all_analyst_facts(
    user_id: str, limit: int = 30, analyst_handle: str | None = None, since_days: int | None = None
) -> list[dict]:
    """Fetch recent analyst claims across all tickers for a user — used when no ticker is specified.

    When analyst_handle is given, filters at the DB level so a "tell me more
    about analyst X" request isn't silently starved by other analysts' more
    recent claims filling up the default `limit`.

    When since_days is given, restricts to claims published in that trailing
    window (used for "what did my analysts say" — a weekly check-in, not an
    open-ended archive dump).
    """
    q = service_client().table("fact_ledger").select(
        "ticker, claim, claim_type, source_url, video_title, published_at, "
        "analyst_sources!inner(handle, platform)"
    ).eq("user_id", user_id)
    if analyst_handle:
        q = q.eq("analyst_sources.handle", analyst_handle)
    if since_days is not None:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=since_days)).isoformat()
        q = q.gte("published_at", cutoff)
    res = q.order("published_at", desc=True).limit(limit).execute()
    return res.data or []


def get_analyst_facts(user_id: str, ticker: str, limit: int = 10) -> list[dict]:
    """Fetch recent analyst claims about a specific ticker for use in evaluations."""
    res = service_client().table("fact_ledger").select(
        "ticker, claim, claim_type, source_url, video_title, published_at, "
        "analyst_sources(handle, platform)"
    ).eq("user_id", user_id).eq("ticker", ticker.upper()).order(
        "published_at", desc=True
    ).limit(limit).execute()
    return res.data or []


def get_builtin_strategies_by_names(names: list[str]) -> list[dict]:
    """Fetch BUILT-IN (seed) strategy rows only.

    Built-in rows are the deployment-wide reference pattern library seeded in
    migration 003 and are identified by `analyst_id IS NULL AND user_id IS NULL`.
    This is the only safe source for the shared pattern interpretation/stance
    rendered into the LLM context bundle, because any tenant-written row could
    carry attacker-controlled text (prompt injection / cross-tenant poisoning).
    """
    if not names:
        return []
    res = (
        service_client()
        .table("strategies")
        .select("name, signal, pattern_type, interpretation, stance_hint, reliability")
        .in_("name", names)
        .is_("analyst_id", "null")
        .is_("user_id", "null")
        .execute()
    )
    return res.data or []


def get_user_analyst_strategies_by_names(user_id: str, names: list[str]) -> list[dict]:
    """Fetch the requesting user's own analyst-sourced strategy rows for these names.

    Returned rows are strictly scoped to `user_id`. Callers MUST treat the
    free-text fields (`interpretation`, `description`) as untrusted third-party
    content when rendering them into prompts (delimit/label them explicitly).
    """
    if not user_id or not names:
        return []
    res = (
        service_client()
        .table("strategies")
        .select(
            "name, signal, pattern_type, interpretation, stance_hint, reliability, source_url, "
            "analyst_sources(handle)"
        )
        .eq("user_id", user_id)
        .in_("name", names)
        .not_.is_("analyst_id", "null")
        .execute()
    )
    return res.data or []


def get_strategies_by_names(names: list[str]) -> list[dict]:
    """Backward-compatible wrapper. Returns BUILT-IN rows only.

    Historically this read the whole `strategies` table unscoped, which allowed
    cross-tenant content poisoning. Any existing caller gets the safe,
    seed-only behavior; new code should call `get_builtin_strategies_by_names`
    (and, if it has a verified user_id, merge `get_user_analyst_strategies_by_names`
    as explicitly delimited untrusted content).
    """
    return get_builtin_strategies_by_names(names)


def get_recent_evaluations(user_id: str, limit: int = 20) -> list[dict]:
    res = service_client().table("evaluations").select(
        "ticker, overview, bull_case, bear_case, confidence, youtube_source, generated_at"
    ).eq("user_id", user_id).order("generated_at", desc=True).limit(limit).execute()
    return res.data or []


# ---------------- Chat session history ----------------
# The backend uses the service-role client, which bypasses RLS — every
# function below scopes explicitly by user_id (the real access-control gate;
# RLS on chat_sessions/chat_messages is defense-in-depth, not primary).

def create_chat_session(user_id: str, title: str) -> dict:
    res = service_client().table("chat_sessions").insert(
        {"user_id": user_id, "title": title}
    ).execute()
    return res.data[0]


def list_chat_sessions(user_id: str, limit: int = 50) -> list[dict]:
    res = service_client().table("chat_sessions").select(
        "id, title, created_at, updated_at"
    ).eq("user_id", user_id).order("updated_at", desc=True).limit(limit).execute()
    return res.data or []


def get_chat_session(user_id: str, session_id: str) -> dict | None:
    """Returns None if the session doesn't exist or isn't owned by user_id —
    callers must turn that into a 404, never a 200 with empty data."""
    res = service_client().table("chat_sessions").select(
        "id, title, conversation_state, created_at, updated_at"
    ).eq("id", session_id).eq("user_id", user_id).limit(1).execute()
    return res.data[0] if res.data else None


def get_chat_messages(user_id: str, session_id: str, limit: int = 500) -> list[dict]:
    res = service_client().table("chat_messages").select(
        "type, content, created_at"
    ).eq("session_id", session_id).eq("user_id", user_id).order(
        "seq"
    ).limit(limit).execute()
    return res.data or []


def append_chat_message(
    user_id: str, session_id: str, msg_type: str, content: dict, state: dict
) -> dict | None:
    """Insert a message and update the session's conversation_state/updated_at
    in the same call. Returns None if the session isn't owned by user_id."""
    session = get_chat_session(user_id, session_id)
    if session is None:
        return None

    res = service_client().table("chat_messages").insert({
        "session_id": session_id,
        "user_id": user_id,
        "type": msg_type,
        "content": content,
    }).execute()

    service_client().table("chat_sessions").update({
        "conversation_state": state,
        "updated_at": _now(),
    }).eq("id", session_id).eq("user_id", user_id).execute()

    return res.data[0]


def delete_chat_session(user_id: str, session_id: str) -> None:
    service_client().table("chat_sessions").delete().eq(
        "id", session_id
    ).eq("user_id", user_id).execute()
