"""
All Supabase data operations, scoped to a verified user_id.
Uses the service-role client (bypasses RLS) — callers MUST pass a user_id
that came from a verified token (see app/auth.py).
"""
import logging
import re
from datetime import datetime, timedelta, timezone
from app.supa import service_client

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------- Shared strategy library — validation + reserved names ----------------
# These names are the built-in (analyst_id IS NULL) seeded rows in public.strategies
# (see supabase/migrations/003_strategies.sql). An analyst-sourced strategy MUST NOT
# collide with any of these names or it would overwrite shared, read-only knowledge
# consumed by every tenant. Keep in sync with _KNOWN_PATTERNS in app/tools/candle_patterns.py.
_RESERVED_STRATEGY_NAMES = frozenset({
    "Doji", "Dragonfly Doji", "Gravestone Doji", "Hammer", "Hanging Man",
    "Inverted Hammer", "Shooting Star", "Bullish Marubozu", "Bearish Marubozu",
    "Spinning Top", "Bullish Engulfing", "Bearish Engulfing", "Bullish Harami",
    "Bearish Harami", "Piercing Pattern", "Dark Cloud Cover", "Tweezer Bottom",
    "Tweezer Top", "Morning Star", "Evening Star", "Morning Doji Star",
    "Evening Doji Star", "Three White Soldiers", "Three Black Crows",
    "Three Inside Up", "Three Inside Down",
})

_STRATEGY_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.,'/()\-]{1,79}$")
_SIGNAL_ENUM = {"bullish", "bearish", "neutral"}
_PATTERN_TYPE_ENUM = {"reversal", "continuation", "indecision"}
_STANCE_ENUM = {"consider_buy", "consider_sell", "hold", "watch"}
_RELIABILITY_ENUM = {"low", "medium", "high"}


class InvalidAnalystStrategy(ValueError):
    """Raised when an LLM-extracted analyst strategy fails validation and must
    not be persisted to the shared `strategies` table."""


def _validate_analyst_strategy(strategy: dict) -> dict:
    """Validate an LLM-extracted analyst strategy before persisting.

    Rejects: names colliding with built-in seeded patterns (which would overwrite
    shared knowledge), name length/charset violations, and enum values outside the
    DB check constraints. Returns a cleaned dict ready to upsert.
    """
    name = (strategy.get("name") or "").strip()
    if not name or not _STRATEGY_NAME_RE.match(name):
        raise InvalidAnalystStrategy(f"invalid strategy name: {name!r}")
    if name in _RESERVED_STRATEGY_NAMES:
        # Would overwrite a built-in seeded pattern consumed by every tenant.
        raise InvalidAnalystStrategy(
            f"strategy name {name!r} collides with a built-in pattern; refusing"
        )

    signal = (strategy.get("signal") or "neutral").strip().lower()
    if signal not in _SIGNAL_ENUM:
        raise InvalidAnalystStrategy(f"invalid signal: {signal!r}")

    pattern_type = (strategy.get("pattern_type") or "reversal").strip().lower()
    if pattern_type not in _PATTERN_TYPE_ENUM:
        raise InvalidAnalystStrategy(f"invalid pattern_type: {pattern_type!r}")

    stance = (strategy.get("stance_hint") or "watch").strip().lower()
    if stance not in _STANCE_ENUM:
        raise InvalidAnalystStrategy(f"invalid stance_hint: {stance!r}")

    reliability = (strategy.get("reliability") or "medium").strip().lower()
    if reliability not in _RELIABILITY_ENUM:
        raise InvalidAnalystStrategy(f"invalid reliability: {reliability!r}")

    description = (strategy.get("description") or "")
    if len(description) > 4000:
        description = description[:4000]

    return {
        "name": name,
        "signal": signal,
        "pattern_type": pattern_type,
        "stance_hint": stance,
        "reliability": reliability,
        "description": description,
    }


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
    """Upsert an analyst-sourced strategy into the strategies table.

    Tenant-isolated: conflicts are resolved on (user_id, analyst_id, name) so that
    one tenant's ingestion can never overwrite another tenant's row or a built-in
    seeded pattern (analyst_id IS NULL). The LLM-extracted fields are validated
    first — reserved pattern names and malformed/enum-violating values are
    rejected via InvalidAnalystStrategy and never reach the database.
    """
    if not user_id or not analyst_id:
        # Defense-in-depth: never write an analyst-sourced row that could be mistaken
        # for a built-in seed (analyst_id IS NULL) or an unattributed global row.
        raise InvalidAnalystStrategy("user_id and analyst_id are required")

    clean = _validate_analyst_strategy(strategy)
    service_client().table("strategies").upsert({
        "name": clean["name"],
        "category": "single",  # analyst strategies default to single; can be overridden
        "candle_count": 1,
        "signal": clean["signal"],
        "pattern_type": clean["pattern_type"],
        "description": clean["description"],
        "interpretation": clean["description"],
        "stance_hint": clean["stance_hint"],
        "reliability": clean["reliability"],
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


def get_strategies_by_names(names: list[str], user_id: str | None = None) -> list[dict]:
    """Fetch strategy rows for the given pattern names.

    Returns only tenant-safe rows: built-in seeded patterns (analyst_id IS NULL)
    plus, when ``user_id`` is provided, that user's own analyst-sourced strategies.
    One tenant's analyst-sourced rows are never returned to another tenant — this
    is the read-side companion to the tenant-scoped upsert in
    save_analyst_strategy(). Callers that have no user context (e.g. the shared
    candlestick-pattern detector tool) should omit ``user_id`` to get only the
    read-only built-in seeds.
    """
    if not names:
        return []
    sb = service_client()
    builtin = sb.table("strategies").select(
        "name, signal, pattern_type, interpretation, stance_hint, reliability"
    ).in_("name", names).is_("analyst_id", "null").execute()
    rows = list(builtin.data or [])
    if user_id:
        own = sb.table("strategies").select(
            "name, signal, pattern_type, interpretation, stance_hint, reliability"
        ).in_("name", names).eq("user_id", user_id).not_.is_(
            "analyst_id", "null"
        ).execute()
        rows.extend(own.data or [])
    return rows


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
