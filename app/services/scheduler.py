"""
APScheduler — daily 6am UTC sync for all users' YouTube analysts.
Started from app/main.py on application startup.
"""
import logging
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app import store
from app.services.sync import sync_analyst

logger = logging.getLogger(__name__)
_scheduler: BackgroundScheduler | None = None


def _daily_sync():
    """Run once per day: sync every YouTube analyst for every user."""
    logger.info("scheduler | daily analyst sync starting")
    # Get all distinct users who have YouTube analysts
    res = store.service_client().table("analyst_sources").select(
        "user_id"
    ).eq("platform", "youtube").execute()

    user_ids = list({row["user_id"] for row in (res.data or [])})
    logger.info("scheduler | syncing %d user(s)", len(user_ids))

    for user_id in user_ids:
        analysts = store.get_analysts_for_sync(user_id)
        for analyst in analysts:
            try:
                result = sync_analyst(user_id, analyst)
                logger.info(
                    "scheduler | %s: %d video(s) %d fact(s) %d strategy/ies",
                    result.handle, result.videos_processed,
                    result.facts_saved, result.strategies_saved,
                )
            except Exception as e:
                logger.error("scheduler | %s failed: %s", analyst["handle"], e)

    logger.info("scheduler | daily sync complete")


def start():
    global _scheduler
    if _scheduler and _scheduler.running:
        return
    _scheduler = BackgroundScheduler(timezone="UTC")
    _scheduler.add_job(_daily_sync, CronTrigger(hour=6, minute=0), id="daily_analyst_sync")
    _scheduler.start()
    logger.info("scheduler | started — daily analyst sync at 06:00 UTC")


def stop():
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("scheduler | stopped")
