import logging
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.auth import get_current_user_id
from app.supa import service_client
from app.portfolio.sources import get_broker_source, available_brokers

logger = logging.getLogger(__name__)
router = APIRouter()


class ConnectRequest(BaseModel):
    broker: str


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sync_holdings(user_id: str, broker: str) -> list[dict]:
    """
    Pull holdings from the broker source and make them the source of truth
    for that broker: replace any existing broker-sourced rows with fresh ones.
    Manual holdings are left untouched in the DB (hidden by the UI while connected).
    """
    source = get_broker_source(broker)
    source_tag = f"broker:{broker}"
    sb = service_client()

    holdings = source.get_holdings()

    # Remove this broker's previous holdings, then insert the fresh set.
    sb.table("holdings").delete().eq("user_id", user_id).eq("source", source_tag).execute()

    rows = [
        {
            "user_id": user_id,
            "ticker": h.ticker,
            "shares": h.shares,
            "avg_cost": h.avg_cost,
            "source": source_tag,
        }
        for h in holdings
    ]
    if rows:
        # Broker rows are independent of manual rows (unique on user_id,ticker,source),
        # so manual holdings are never touched.
        sb.table("holdings").upsert(rows, on_conflict="user_id,ticker,source").execute()

    sb.table("connected_accounts").update(
        {"last_synced": _now(), "status": "connected"}
    ).eq("user_id", user_id).eq("broker", broker).execute()

    logger.info("Broker sync | user=%s broker=%s holdings=%d", user_id, broker, len(rows))
    return rows


@router.get("/broker/available")
def list_available():
    return {"brokers": available_brokers()}


@router.get("/broker/status")
def status(user_id: str = Depends(get_current_user_id)):
    res = service_client().table("connected_accounts").select(
        "broker, status, last_synced"
    ).eq("user_id", user_id).execute()
    return {"accounts": res.data}


@router.post("/broker/connect")
def connect(req: ConnectRequest, user_id: str = Depends(get_current_user_id)):
    try:
        get_broker_source(req.broker)  # validate
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    sb = service_client()
    sb.table("connected_accounts").upsert(
        {
            "user_id": user_id,
            "broker": req.broker,
            "status": "connected",
            "last_synced": _now(),
        },
        on_conflict="user_id,broker",
    ).execute()

    holdings = _sync_holdings(user_id, req.broker)
    return {"broker": req.broker, "holdings": holdings}


@router.post("/broker/sync")
def sync(req: ConnectRequest, user_id: str = Depends(get_current_user_id)):
    try:
        holdings = _sync_holdings(user_id, req.broker)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"broker": req.broker, "holdings": holdings}


@router.post("/broker/disconnect")
def disconnect(req: ConnectRequest, user_id: str = Depends(get_current_user_id)):
    sb = service_client()
    source_tag = f"broker:{req.broker}"
    # Remove broker-sourced holdings; manual holdings reappear.
    sb.table("holdings").delete().eq("user_id", user_id).eq("source", source_tag).execute()
    sb.table("connected_accounts").delete().eq("user_id", user_id).eq("broker", req.broker).execute()
    logger.info("Broker disconnect | user=%s broker=%s", user_id, req.broker)
    return {"broker": req.broker, "disconnected": True}
