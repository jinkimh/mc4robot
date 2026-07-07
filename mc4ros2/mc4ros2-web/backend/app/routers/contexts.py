"""Execution context router (Phase 1)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Response

from app.artifacts.context_store import context_store
from app.artifacts.store import session_store
from app.models.context import (
    ExecutionContext,
    ExecutionContextCreate,
    PreflightRequest,
    PreflightResult,
)
from app.services.context_preflight import run_context_preflight

router = APIRouter(prefix="/api/contexts", tags=["contexts"])


@router.post("", response_model=ExecutionContext, status_code=201)
async def create_context(req: ExecutionContextCreate):
    return context_store.create_context(req)


@router.get("", response_model=list[ExecutionContext])
async def list_contexts():
    return context_store.list_contexts()


@router.get("/{context_id}", response_model=ExecutionContext)
async def get_context(context_id: str):
    ctx = context_store.get_context(context_id)
    if not ctx:
        raise HTTPException(status_code=404, detail=f"Context not found: {context_id}")
    return ctx


@router.delete("/{context_id}", status_code=204, response_class=Response)
async def delete_context(context_id: str):
    if not context_store.delete_context(context_id):
        raise HTTPException(status_code=404, detail=f"Context not found: {context_id}")
    # Clear stale bindings on sessions referencing this context.
    for meta in session_store.list_sessions():
        if meta.context_id == context_id:
            session_store.set_context_id(meta.session_id, None)
    return Response(status_code=204)


@router.post("/{context_id}/preflight", response_model=PreflightResult)
async def preflight_context(context_id: str, req: PreflightRequest = PreflightRequest()):
    try:
        return await asyncio.to_thread(run_context_preflight, context_id, req)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
