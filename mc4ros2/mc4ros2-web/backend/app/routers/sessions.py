"""Session management router."""

from fastapi import APIRouter, HTTPException

from app.artifacts.context_store import context_store
from app.artifacts.store import session_store
from app.models.session import BindSessionContextRequest, CreateSessionRequest, SessionMeta

router = APIRouter(prefix="/api/session", tags=["sessions"])


@router.post("", response_model=SessionMeta, status_code=201)
async def create_session(req: CreateSessionRequest = CreateSessionRequest()):
    meta = session_store.create_session(
        name=req.name,
        workspace_path=req.workspace_path,
    )
    return meta


@router.get("", response_model=list[SessionMeta])
async def list_sessions():
    return session_store.list_sessions()


@router.get("/{session_id}", response_model=SessionMeta)
async def get_session(session_id: str):
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    return meta


@router.delete("/{session_id}", status_code=204)
async def delete_session(session_id: str):
    if not session_store.delete_session(session_id):
        raise HTTPException(status_code=404, detail="Session not found")


@router.put("/{session_id}/context", response_model=SessionMeta)
async def bind_session_context(session_id: str, req: BindSessionContextRequest):
    if req.context_id and not context_store.get_context(req.context_id):
        raise HTTPException(status_code=404, detail=f"Context not found: {req.context_id}")
    meta = session_store.set_context_id(session_id, req.context_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    return meta
