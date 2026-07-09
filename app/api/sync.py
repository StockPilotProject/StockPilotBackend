"""
On-demand analyst sync endpoints.
POST /api/sync/analysts         — sync all YouTube analysts for the user
POST /api/sync/analysts/{id}    — sync one specific analyst
GET  /api/sync/analysts/{id}    — get last sync status for one analyst
POST /api/sync/cron             — sync every analyst for every user; called by GCP Cloud Scheduler
"""
import os
from fastapi import APIRouter, Depends, Header, HTTPException
from app.auth import get_current_user_id
from app import store
from app.services.sync import sync_analyst, sync_all_analysts, sync_all_users

router = APIRouter()


@router.post("/sync/cron")
def sync_cron(x_sync_secret: str | None = Header(default=None)):
    """
    Daily sync trigger for GCP Cloud Scheduler. Not user-authenticated —
    protected by a shared secret header instead, since it acts on all users.
    """
    if os.getenv("SYNC_CRON_ENABLED", "false").lower() != "true":
        raise HTTPException(status_code=503, detail="Cron sync is disabled")

    expected = os.getenv("SYNC_CRON_SECRET")
    if not expected or x_sync_secret != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing sync secret")

    results = sync_all_users()
    return {
        "synced": len(results),
        "videos_processed": sum(r.videos_processed for r in results),
        "facts_saved": sum(r.facts_saved for r in results),
        "strategies_saved": sum(r.strategies_saved for r in results),
    }


@router.post("/sync/analysts")
def sync_all(user_id: str = Depends(get_current_user_id)):
    """Trigger an immediate sync for all YouTube analysts the user follows."""
    results = sync_all_analysts(user_id)
    return {
        "synced": len(results),
        "results": [
            {
                "analyst_id": r.analyst_id,
                "handle": r.handle,
                "videos_processed": r.videos_processed,
                "facts_saved": r.facts_saved,
                "strategies_saved": r.strategies_saved,
                "pending_captions": r.pending_captions,
                "errors": r.errors,
            }
            for r in results
        ],
    }


@router.post("/sync/analysts/{analyst_id}")
def sync_one(analyst_id: str, user_id: str = Depends(get_current_user_id)):
    """Trigger an immediate sync for one analyst."""
    analysts = store.get_analysts_for_sync(user_id)
    analyst = next((a for a in analysts if a["id"] == analyst_id), None)
    if not analyst:
        raise HTTPException(status_code=404, detail="Analyst not found")
    result = sync_analyst(user_id, analyst)
    return {
        "analyst_id": result.analyst_id,
        "handle": result.handle,
        "videos_processed": result.videos_processed,
        "facts_saved": result.facts_saved,
        "strategies_saved": result.strategies_saved,
        "pending_captions": result.pending_captions,
        "errors": result.errors,
    }


@router.get("/sync/analysts/{analyst_id}")
def sync_status(analyst_id: str, user_id: str = Depends(get_current_user_id)):
    """Get last sync time and ingested video count for an analyst."""
    analysts = store.get_analysts_for_sync(user_id)
    analyst = next((a for a in analysts if a["id"] == analyst_id), None)
    if not analyst:
        raise HTTPException(status_code=404, detail="Analyst not found")
    res = store.service_client().table("ingested_videos").select(
        "video_id, video_title, published_at, ingested_at"
    ).eq("analyst_id", analyst_id).order("ingested_at", desc=True).limit(5).execute()
    return {
        "analyst_id": analyst_id,
        "handle": analyst["handle"],
        "last_fetched": analyst.get("last_fetched"),
        "recent_videos": res.data or [],
    }
