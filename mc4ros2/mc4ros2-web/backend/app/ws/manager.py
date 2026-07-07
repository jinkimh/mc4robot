"""WebSocket connection manager."""

import asyncio
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

from fastapi import WebSocket


class WsManager:
    """Manages per-session WebSocket connections and broadcasts structured events."""

    def __init__(self) -> None:
        self._connections: dict[str, list[WebSocket]] = defaultdict(list)

    async def connect(self, session_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._connections[session_id].append(ws)

    def disconnect(self, session_id: str, ws: WebSocket) -> None:
        conns = self._connections.get(session_id, [])
        if ws in conns:
            conns.remove(ws)

    async def broadcast(self, session_id: str, message: dict[str, Any]) -> None:
        """Send a JSON message to all connected clients for a session."""
        dead: list[WebSocket] = []
        for ws in list(self._connections.get(session_id, [])):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(session_id, ws)

    async def log(self, session_id: str, msg: str, level: str = "info") -> None:
        import time
        await self.broadcast(session_id, {
            "type": "log",
            "level": level,
            "msg": msg,
            "ts": int(time.time() * 1000),
        })

    async def progress(self, session_id: str, stage: str, pct: int, sub_task: str = "") -> None:
        await self.broadcast(session_id, {
            "type": "progress",
            "stage": stage,
            "pct": pct,
            "sub_task": sub_task,
        })

    async def artifact(self, session_id: str, name: str, size_bytes: int = 0) -> None:
        await self.broadcast(session_id, {
            "type": "artifact",
            "name": name,
            "size_bytes": size_bytes,
        })

    async def stage_complete(self, session_id: str, stage: str, duration_sec: float) -> None:
        await self.broadcast(session_id, {
            "type": "stage_complete",
            "stage": stage,
            "duration_sec": round(duration_sec, 1),
        })

    async def stage_failed(self, session_id: str, stage: str, error: str) -> None:
        await self.broadcast(session_id, {
            "type": "stage_failed",
            "stage": stage,
            "error": error,
        })

    async def warning(self, session_id: str, code: str, msg: str, chain: str = "") -> None:
        await self.broadcast(session_id, {
            "type": "warning",
            "code": code,
            "chain": chain,
            "msg": msg,
        })


# Singleton used across all routers
ws_manager = WsManager()


async def log_relay(session_id: str, queue: asyncio.Queue, stage: Optional[str] = None) -> None:
    """Relay messages from a stage runner queue to WebSocket clients.

    If ``stage`` is provided, log messages are also appended to
    ``{stage_dir}/run.log`` for persistent access after the session ends.
    """
    log_file: Optional[Any] = None
    if stage:
        from app.artifacts.store import session_store
        log_path: Path = session_store.get_stage_dir(session_id, stage) / "run.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            log_file = log_path.open("a", encoding="utf-8")
        except OSError:
            log_file = None

    try:
        while True:
            msg = await queue.get()
            if msg is None:  # sentinel — stop relay
                break
            await ws_manager.broadcast(session_id, msg)
            if log_file and isinstance(msg, dict) and msg.get("type") == "log":
                ts = msg.get("ts", "")
                level = msg.get("level", "info").upper()
                text = msg.get("msg", "")
                log_file.write(f"[{ts}] [{level}] {text}\n")
                log_file.flush()
            queue.task_done()
    finally:
        if log_file:
            log_file.close()
