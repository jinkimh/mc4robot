"""Context binding/validation helpers for stage/run execution."""

from __future__ import annotations

from fastapi import HTTPException

from app.artifacts.context_store import context_store
from app.artifacts.store import session_store
from app.models.context import ContextStatus, ExecutionContext
from app.models.session import SessionMeta


def ensure_session_context(
    *,
    session_id: str,
    meta: SessionMeta,
    requested_context_id: str,
    stage_name: str,
) -> ExecutionContext:
    if not requested_context_id:
        raise HTTPException(status_code=400, detail=f"{stage_name}: context_id is required")

    if meta.context_id and meta.context_id != requested_context_id:
        raise HTTPException(
            status_code=409,
            detail=(
                f"{stage_name}: context mismatch "
                f"(session={meta.context_id}, request={requested_context_id})"
            ),
        )

    if not meta.context_id:
        session_store.set_context_id(session_id, requested_context_id)

    ctx = context_store.get_context(requested_context_id)
    if not ctx:
        raise HTTPException(status_code=404, detail=f"Context not found: {requested_context_id}")
    if ctx.status != ContextStatus.READY:
        raise HTTPException(
            status_code=400,
            detail=(
                f"{stage_name}: context '{ctx.name}' is {ctx.status.value}. "
                "Run preflight and ensure READY."
            ),
        )
    return ctx
