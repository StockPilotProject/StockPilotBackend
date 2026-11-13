"""
Analyst sync service — core logic shared by the scheduler and on-demand API.

sync_analyst(user_id, analyst_row) → SyncResult
sync_all_analysts(user_id)         → list[SyncResult]
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from app.config import LLM
from app.agents.ingest_agent import classify_transcript
from app.services.youtube_monitor import (
    fetch_new_videos,
    fetch_transcript_for_video,
    ChannelFetchError,
)
from app.tools.youtube import TranscriptBlocked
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
    except ChannelFetchError as e:
        # Already sanitized inside youtube_monitor — safe to surface to the caller.
        result.errors.append(str(e))
        logger.error("sync | %s channel fetch failed (status=%s): %s",
                     analyst["handle"], getattr(e, "status", None), e)
        return result
    except ValueError as e:
        # Expected "not found" / "invalid handle" errors — these only reference
        # the user-supplied handle (which the user already owns), not internals.
        result.errors.append(str(e))
        logger.error("sync | %s channel fetch failed: %s", analyst["handle"], e)
        return result
    except Exception as e:
        # Never interpolate the raw exception into the response: upstream
        # exception text can carry credentials or internal configuration
        # (e.g. googleapiclient.errors.HttpError contains the request URI with
        # the developer key, config errors can name internal env vars).
        result.errors.append("Channel fetch failed")
        logger.error("sync | %s channel fetch failed: %s", analyst["handle"], e)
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
            # these videos. Report it so it doesn't look like "0 new videos," but
            # with a fixed message so proxy/transport exception text (which can
            # reference internal env-var names) stays out of the response.
            result.errors.append("Transcript fetch blocked by YouTube (IP throttled)")
            logger.error("sync | %s: transcript fetch blocked, aborting run: %s", analyst["handle"], e)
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
                # Log full detail server-side; return a fixed, non-sensitive
                # message so upstream exception text (which can carry API keys
                # or env-var names) doesn't leak via SyncResult.errors.
                logger.error("sync | %s failed: %s", analyst["handle"], e)
                results.append(SyncResult(
                    analyst_id=analyst["id"],
                    handle=analyst["handle"],
                    errors=["Analyst sync failed"],
                ))

    logger.info("sync | daily cron complete: %d analyst(s) synced", len(results))
    return results
