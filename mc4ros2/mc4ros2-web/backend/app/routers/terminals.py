"""Embedded PTY terminal router."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from starlette.responses import Response

from app.artifacts.context_store import context_store
from app.models.context import ContextStatus
from app.models.terminal import (
    CreateTerminalRequest,
    TerminalInfo,
    TerminalResizeRequest,
    TerminalStdinRequest,
)
from app.services.terminal_service import terminal_service

router = APIRouter(tags=["terminals"])


@router.post("/api/terminals", response_model=TerminalInfo, status_code=201)
async def create_terminal(req: CreateTerminalRequest):
    ctx = context_store.get_context(req.context_id)
    if not ctx:
        raise HTTPException(status_code=404, detail=f"Context not found: {req.context_id}")
    if ctx.status != ContextStatus.READY:
        raise HTTPException(status_code=400, detail=f"Context '{ctx.name}' is {ctx.status.value}")
    try:
        loop = asyncio.get_running_loop()
        return terminal_service.create_terminal(
            context_id=req.context_id,
            name=req.name,
            cwd=req.cwd,
            cols=req.cols,
            rows=req.rows,
            command=req.command,
            loop=loop,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/terminals", response_model=list[TerminalInfo])
async def list_terminals():
    return terminal_service.list_terminals()


@router.get("/api/terminals/{terminal_id}", response_model=TerminalInfo)
async def get_terminal(terminal_id: str):
    info = terminal_service.get_terminal(terminal_id)
    if not info:
        raise HTTPException(status_code=404, detail=f"Terminal not found: {terminal_id}")
    return info


@router.post("/api/terminals/{terminal_id}/stdin")
async def terminal_stdin(terminal_id: str, req: TerminalStdinRequest):
    try:
        terminal_service.write_stdin(terminal_id, req.data)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True}


@router.post("/api/terminals/{terminal_id}/resize")
async def terminal_resize(terminal_id: str, req: TerminalResizeRequest):
    try:
        terminal_service.resize(terminal_id, req.cols, req.rows)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True}


@router.delete("/api/terminals/{terminal_id}", status_code=204, response_class=Response)
async def close_terminal(terminal_id: str):
    terminal_service.close_terminal(terminal_id)
    return Response(status_code=204)


@router.websocket("/ws/terminals/{terminal_id}")
async def terminal_stream(websocket: WebSocket, terminal_id: str):
    await websocket.accept()
    try:
        queue = terminal_service.subscribe(terminal_id)
    except ValueError:
        await websocket.send_json({"type": "error", "detail": f"Terminal not found: {terminal_id}"})
        await websocket.close(code=1008)
        return
    try:
        while True:
            msg = await queue.get()
            await websocket.send_json(msg)
            if msg.get("type") == "exit":
                # keep connection open for late user input; client may close.
                continue
    except WebSocketDisconnect:
        pass
    finally:
        terminal_service.unsubscribe(terminal_id, queue)
