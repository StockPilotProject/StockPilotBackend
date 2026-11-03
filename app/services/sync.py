"""
Analyst sync service — core logic shared by the scheduler and on-demand API.

sync_analyst(user_id, analyst_row) → SyncResult
sync_all_analysts(user_id)         → list[SyncResult]
"""
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from googleapiclient.errors import HttpError

from app.config import LLM
from app.agents.ingest_agent import classify_transcript
from app.services.youtube_monitor import fetch_new_videos, fetch_transcript_for_video
from app.tools.youtube import TranscriptBlocked
from app.log_redaction import redact_secrets
from app import store


logger = logging.getLogger(__name__)

# YouTube's auto-captions can take hours (sometimes longer) to generate for a
# freshly-published video. Within this window, a missing transcript is treated
# as "not ready yet" (retry on the next sync) rather than "never available."
_TRANSCRIPT_GRACE_PERIOD = timedelta(days=3)


@dataclass
class SyncResult:
    analyst_id: str
    handle: str
    videos_processed: int = 0
    facts_saved: int = 0
    strategies_saved: int = 0
    pending_captions: int = 0  # found but no transcript yet — will retry on a later sync
    errors: list[str] = field(default_factory=list)


def sync_analyst(user_id: str, analyst: dict) -> SyncResult:
    """
    Sync one analyst: check for new YouTube videos, ingest transcripts, classify content.
    analyst dict: {id, handle, url, platform, last_fetched}
    """
    result = SyncResult(analyst_id=analyst["id"], handle=analyst["handle"])

    if analyst["platform"] != "youtube":
        result.errors.append(f"Platform '{analyst['platform']}' not yet supported")
        return result

    channel_url = analyst.get("url") or analyst["handle"]
    last_fetched_str = analyst.get("last_fetched")
    since = None
    if last_fetched_str:
        since = datetime.fromisoformat(last_fetched_str.replace("Z", "+00:00"))

    try:
        videos = fetch_new_videos(channel_url, since)
    except HttpError as e:
        # The YouTube Data API client raises HttpError on any non-2xx response.
        # Its str/repr embeds self.uri, which contains `key=<YOUTUBE_API_KEY>`
        # because the discovery client appends the developer key to every
        # request URL. Never put that string in a client-visible field or in
        # a log line unscrubbed. Classify by status, emit a stable message
        # plus a correlation id, and log structured status/details only.
        correlation_id = uuid.uuid4().hex[:12]
        status = getattr(getattr(e, "resp", None), "status", None)
        if status == 403:
            classified = "channel fetch failed (upstream quota or permission denied)"
        elif status == 404:
            classified = "channel fetch failed (channel not found upstream)"
        elif status == 429:
            classified = "channel fetch failed (upstream rate limited)"
        elif isinstance(status, int) and 500 <= status < 600:
            classified = "channel fetch failed (upstream service error)"
        else:
            classified = "channel fetch failed (upstream error)"
        result.errors.append(f"{classified} [ref={correlation_id}]")
        # Log only structured, non-sensitive fields. error_details is a parsed
        # JSON payload from the API and does not include the request URI.
        error_details = getattr(e, "error_details", None)
        logger.error(
            "sync | %s channel fetch failed ref=%s status=%s details=%s",
            analyst["handle"], correlation_id, status, error_details,
        )
        return result
    except Exception as e:
        # Fallback: any other upstream failure. Do NOT interpolate the raw
        # exception into a client-visible field — third-party libraries can
        # embed secrets in their exception text. Scrub before logging too.
        correlation_id = uuid.uuid4().hex[:12]
        result.errors.append(f"channel fetch failed (unexpected error) [ref={correlation_id}]")
        logger.error(
            "sync | %s channel fetch failed ref=%s type=%s: %s",
            analyst["handle"], correlation_id, type(e).__name__, redact_secrets(str(e)),
        )
        return result

    now = datetime.now(timezone.utc)
    pending_cutoff = None  # earliest still-awaiting-transcript video's published_at, if any

    for video in videos:
        if store.is_video_ingested(analyst["id"], video["video_id"]):
            logger.info("sync | already ingested %s, skipping", video["video_id"])
            continue

        try:
            transcript = fetch_transcript_for_video(video["video_url"])
        except TranscriptBlocked as e:
            # YouTube is blocking this server's IP. Every remaining video in this
            # run will hit the same wall, so stop now and leave last_fetched
            # untouched — once a residential proxy is configured, the next sync
            # re-checks this same window instead of having silently skipped past
            # these videos. Report it so it doesn't look like "0 new videos."
            # Do not include the raw exception text in the client-visible
            # error — return a static classified message plus a correlation id
            # and keep the redacted detail in server logs only.
            correlation_id = uuid.uuid4().hex[:12]
            result.errors.append(
                f"transcript fetch blocked by YouTube (IP throttled) [ref={correlation_id}]"
            )
            logger.error(
                "sync | %s: transcript fetch blocked, aborting run ref=%s: %s",
                analyst["handle"], correlation_id, redact_secrets(str(e)),
            )
            return result

        if not transcript:
            published_at = video.get("published_at")
            if published_at and now - published_at < _TRANSCRIPT_GRACE_PERIOD:
                # Likely just not captioned yet — leave it un-ingested so the next
                # sync retries it, and don't let last_fetched advance past it.
                logger.info("sync | %s: no transcript yet for %s, will retry later",
                            analyst["handle"], video["video_id"])
                if pending_cutoff is None or published_at < pending_cutoff:
                    pending_cutoff = published_at
                result.pending_captions += 1
                continue
            # Old enough that a transcript is presumably never coming — give up.
            store.mark_video_ingested(analyst["id"], video)
            continue

        classified = classify_transcript(LLM, transcript, video_title=video.get("title", ""))

        facts_count = store.save_facts(user_id, analyst["id"], classified["facts"], video)
        result.facts_saved += facts_count

        for strategy in classified.get("strategies", []):
            try:
                store.save_analyst_strategy(user_id, analyst["id"], strategy, video)
                result.strategies_saved += 1
            except Exception as e:
                logger.warning("sync | strategy save failed: %s", e)

        store.mark_video_ingested(analyst["id"], video)
        result.videos_processed += 1

    # Cap the cursor just before the earliest pending video so it's re-checked
    # next time, instead of jumping to `now` and skipping it forever.
    cursor = (pending_cutoff - timedelta(seconds=1)) if pending_cutoff else now
    store.update_analyst_last_fetched(analyst["id"], at=cursor)
    logger.info(
        "sync | %s done: %d video(s), %d fact(s), %d strategy/ies%s",
        analyst["handle"], result.videos_processed, result.facts_saved, result.strategies_saved,
        " (some videos pending captions)" if pending_cutoff else "",
    )
    return result


def sync_all_analysts(user_id: str) -> list[SyncResult]:
    """Sync every YouTube analyst for a user. Called by scheduler and bulk endpoint."""
    analysts = store.get_analysts_for_sync(user_id)
    results = []
    for analyst in analysts:
        results.append(sync_analyst(user_id, analyst))
    return results


def sync_all_users() -> list[SyncResult]:
    """Sync every YouTube analyst for every user. Called by the Cloud Scheduler cron endpoint."""
    res = store.service_client().table("analyst_sources").select(
        "user_id"
    ).eq("platform", "youtube").execute()
    user_ids = list({row["user_id"] for row in (res.data or [])})
    logger.info("sync | daily cron: syncing %d user(s)", len(user_ids))

    results = []
    for user_id in user_ids:
        for analyst in store.get_analysts_for_sync(user_id):
            try:
                results.append(sync_analyst(user_id, analyst))
            except Exception as e:
                # Never surface raw exception text to clients or unscrubbed
                # logs — third-party libraries can embed credentials in their
                # exception messages (e.g. googleapiclient HttpError URIs).
                correlation_id = uuid.uuid4().hex[:12]
                logger.error(
                    "sync | %s failed ref=%s type=%s: %s",
                    analyst["handle"], correlation_id, type(e).__name__,
                    redact_secrets(str(e)),
                )
                results.append(SyncResult(
                    analyst_id=analyst["id"],
                    handle=analyst["handle"],
                    errors=[f"sync failed (unexpected error) [ref={correlation_id}]"],
                ))

    logger.info("sync | daily cron complete: %d analyst(s) synced", len(results))
    return results
