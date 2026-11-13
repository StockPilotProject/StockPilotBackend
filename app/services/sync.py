"""
Analyst sync service — core logic shared by the scheduler and on-demand API.

sync_analyst(user_id, analyst_row) → SyncResult
sync_all_analysts(user_id)         → list[SyncResult]
"""
import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from googleapiclient.errors import HttpError

from app.config import LLM
from app.agents.ingest_agent import classify_transcript
from app.services.youtube_monitor import fetch_new_videos, fetch_transcript_for_video
from app.tools.youtube import TranscriptBlocked
from app import store

# Matches `key=<value>` in URLs or exception messages so we can scrub the
# server-side YouTube Data API developer key out of anything we log. The value
# captured by googleapiclient's HttpError.__str__ embeds the full request URI
# including this parameter, so it must be redacted before str(e) is logged.
_API_KEY_RE = re.compile(r"([?&])key=[^&\s\"'>]+")


def _redact(message: str) -> str:
    """Strip `key=<secret>` query parameters from a string before logging."""
    if not message:
        return message
    return _API_KEY_RE.sub(r"\1key=REDACTED", message)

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
        # Record only the upstream status/reason in server logs — never the
        # raw str(e), which embeds the request URI (including the `key=`
        # developer key) for google-api-python-client. The response to the
        # caller gets a stable, non-sensitive string plus an error id so an
        # operator can correlate it with the log line.
        err_id = uuid.uuid4().hex[:12]
        status = getattr(getattr(e, "resp", None), "status", "unknown")
        reason = getattr(e, "reason", None) or "unknown"
        result.errors.append(
            f"Channel fetch failed (upstream status {status}) [error_id={err_id}]"
        )
        logger.error(
            "sync | %s channel fetch failed [error_id=%s]: status=%s reason=%s detail=%s",
            analyst["handle"], err_id, status, reason, _redact(str(e)),
        )
        return result
    except Exception as e:
        err_id = uuid.uuid4().hex[:12]
        result.errors.append(f"Channel fetch failed [error_id={err_id}]")
        logger.error(
            "sync | %s channel fetch failed [error_id=%s]: %s",
            analyst["handle"], err_id, _redact(str(e)),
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
            err_id = uuid.uuid4().hex[:12]
            result.errors.append(
                f"Transcript fetch blocked by YouTube (IP throttled) [error_id={err_id}]"
            )
            logger.error(
                "sync | %s: transcript fetch blocked, aborting run [error_id=%s]: %s",
                analyst["handle"], err_id, _redact(str(e)),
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
                logger.warning("sync | strategy save failed: %s", _redact(str(e)))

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
                err_id = uuid.uuid4().hex[:12]
                logger.error(
                    "sync | %s failed [error_id=%s]: %s",
                    analyst["handle"], err_id, _redact(str(e)),
                )
                results.append(SyncResult(
                    analyst_id=analyst["id"],
                    handle=analyst["handle"],
                    errors=[f"Sync failed [error_id={err_id}]"],
                ))

    logger.info("sync | daily cron complete: %d analyst(s) synced", len(results))
    return results
