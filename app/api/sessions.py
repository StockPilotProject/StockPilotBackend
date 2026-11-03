from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Any, Optional
from app.auth import get_current_user_id
from app import store

router = APIRouter()


def _validate_session_id(session_id: str) -> str:
    """Reject anything that isn't a UUID *before* it reaches PostgREST.

    Supabase's PostgREST surfaces type-cast failures as `postgrest.APIError`
    whose string embeds the raw Postgres message/code/details/hint (internal
    schema and type info from the service-role, RLS-bypassing client). We
    turn a malformed id into a plain 404 here so none of that leaks.
    """
    try:
        UUID(str(session_id))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=404, detail="Session not found")
    return session_id


class SessionCreate(BaseModel):
    title: str = ""


class SessionOut(BaseModel):
    id: str
    title: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class SessionDetailOut(BaseModel):
    id: str
    title: Optional[str] = None
    conversation_state: dict = {}
    messages: list[dict] = []


class MessageIn(BaseModel):
    type: str
    content: dict[str, Any] = {}
    state: dict[str, Any] = {}


@router.post("/sessions", response_model=SessionOut)
def create_session(body: SessionCreate, user_id: str = Depends(get_current_user_id)):
    return store.create_chat_session(user_id, body.title.strip()[:50])


@router.get("/sessions")
def list_sessions(limit: int = 50, user_id: str = Depends(get_current_user_id)):
    return {"sessions": store.list_chat_sessions(user_id, limit=limit)}


@router.get("/sessions/{session_id}", response_model=SessionDetailOut)
def get_session(session_id: str, user_id: str = Depends(get_current_user_id)):
    session_id = _validate_session_id(session_id)
    session = store.get_chat_session(user_id, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    messages = store.get_chat_messages(user_id, session_id)
    return SessionDetailOut(
        id=session["id"],
        title=session.get("title"),
        conversation_state=session.get("conversation_state") or {},
        messages=messages,
    )


@router.post("/sessions/{session_id}/messages")
def add_message(session_id: str, body: MessageIn, user_id: str = Depends(get_current_user_id)):
    session_id = _validate_session_id(session_id)
    result = store.append_chat_message(user_id, session_id, body.type, body.content, body.state)
    if result is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return result


@router.delete("/sessions/{session_id}")
def remove_session(session_id: str, user_id: str = Depends(get_current_user_id)):
    session_id = _validate_session_id(session_id)
    store.delete_chat_session(user_id, session_id)
    return {"deleted": session_id}
