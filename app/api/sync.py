"""
On-demand analyst sync endpoints.
POST /api/sync/analysts         — sync all YouTube analysts for the user
POST /api/sync/analysts/{id}    — sync one specific analyst
GET  /api/sync/analysts/{id}    — get last sync status for one analyst
"""
from fastapi import APIRouter, Depends, HTTPException
from app.auth import get_current_user_id
from app import store
from app.services.sync import sync_analyst, sync_all_analysts

router = APIRouter()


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
