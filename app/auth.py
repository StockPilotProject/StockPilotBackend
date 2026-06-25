import logging
from fastapi import Header, HTTPException
from app.supa import service_client

logger = logging.getLogger(__name__)


async def get_current_user_id(authorization: str = Header(default="")) -> str:
    """
    FastAPI dependency: verify the Supabase access token from the
    Authorization header and return the authenticated user's id.

    The frontend sends `Authorization: Bearer <supabase access_token>`.
    We resolve it against Supabase Auth — no JWT secret needed.
    """
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")

    token = authorization.split(" ", 1)[1].strip()
    try:
        resp = service_client().auth.get_user(token)
    except Exception as e:
        logger.warning("Token verification failed: %s", e)
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    user = getattr(resp, "user", None)
    if not user or not user.id:
        raise HTTPException(status_code=401, detail="Invalid token")
    return user.id
