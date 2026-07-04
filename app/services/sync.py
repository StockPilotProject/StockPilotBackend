"""
Analyst sync service — core logic shared by the scheduler and on-demand API.

sync_analyst(user_id, analyst_row) → SyncResult
sync_all_analysts(user_id)         → list[SyncResult]
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.config import LLM
from app.agents.ingest_agent import classify_transcript
from app.services.youtube_monitor import fetch_new_videos, fetch_transcript_for_video
from app import store

logger = logging.getLogger(__name__)


@dataclass
class SyncResult:
    analyst_id: str
    handle: str
    videos_processed: int = 0
    facts_saved: int = 0
    strategies_saved: int = 0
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
    except Exception as e:
        result.errors.append(f"Channel fetch failed: {e}")
        logger.error("sync | %s channel fetch failed: %s", analyst["handle"], e)
        return result

    for video in videos:
        if store.is_video_ingested(analyst["id"], video["video_id"]):
            logger.info("sync | already ingested %s, skipping", video["video_id"])
            continue

        transcript = fetch_transcript_for_video(video["video_url"])
        if not transcript:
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

    store.update_analyst_last_fetched(analyst["id"])
    logger.info(
        "sync | %s done: %d video(s), %d fact(s), %d strategy/ies",
        analyst["handle"], result.videos_processed, result.facts_saved, result.strategies_saved,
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
                logger.error("sync | %s failed: %s", analyst["handle"], e)
                results.append(SyncResult(analyst_id=analyst["id"], handle=analyst["handle"], errors=[str(e)]))

    logger.info("sync | daily cron complete: %d analyst(s) synced", len(results))
    return results
