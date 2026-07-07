"""MC4ROS2 Pipeline Backend — FastAPI application."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers.runs import initialize_run_runtime
from app.services.terminal_service import terminal_service
from app.ws.manager import ws_manager
from app.routers import (
    artifacts,
    contexts,
    export,
    runs,
    sessions,
    stage_a,
    stage_b,
    stage_c,
    stage_d,
    terminals,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure session storage exists
    settings.sessions_base_dir.mkdir(parents=True, exist_ok=True)
    settings.contexts_base_dir.mkdir(parents=True, exist_ok=True)
    initialize_run_runtime()
    terminal_service.initialize_runtime()
    yield
    # Cleanup on shutdown (if needed)


app = FastAPI(
    title="MC4ROS2 Pipeline API",
    description="Web-based ROS2 formal verification preparation pipeline (Stages A–D)",
    version="0.1.0",
    lifespan=lifespan,
)

# ─── CORS ─────────────────────────────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── REST Routers ─────────────────────────────────────────────────────────────

app.include_router(sessions.router)
app.include_router(contexts.router)
app.include_router(terminals.router)
app.include_router(runs.router)
app.include_router(stage_a.router)
app.include_router(stage_b.router)
app.include_router(stage_c.router)
app.include_router(stage_d.router)
app.include_router(artifacts.router)
app.include_router(export.router)


# ─── Health check ─────────────────────────────────────────────────────────────

@app.get("/api/health", tags=["system"])
async def health():
    return {
        "status": "ok",
        "version": "0.1.0",
        "sessions_dir": str(settings.sessions_base_dir),
        "llm_enabled": settings.llm_enabled and bool(settings.openai_api_key),
    }


# ─── WebSocket endpoint ───────────────────────────────────────────────────────

@app.websocket("/ws/session/{session_id}/logs")
async def websocket_logs(session_id: str, websocket: WebSocket):
    await ws_manager.connect(session_id, websocket)
    try:
        while True:
            # Keep connection alive; actual messages come from stage runners
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(session_id, websocket)
