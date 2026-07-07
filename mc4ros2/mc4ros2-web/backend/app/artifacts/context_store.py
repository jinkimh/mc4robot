"""Filesystem store for execution contexts."""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.config import settings
from app.models.context import ContextStatus, ExecutionContext, ExecutionContextCreate, PreflightResult


class ContextStore:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def create_context(self, req: ExecutionContextCreate) -> ExecutionContext:
        now = datetime.utcnow()
        ctx = ExecutionContext(
            context_id=str(uuid.uuid4()),
            name=req.name,
            ros_setup=req.ros_setup,
            overlay_setup=req.overlay_setup,
            extra_setups=list(req.extra_setups),
            ros_domain_id=req.ros_domain_id,
            rmw_implementation=req.rmw_implementation,
            cwd=req.cwd,
            created_at=now,
            updated_at=now,
        )
        self._save(ctx)
        return ctx

    def get_context(self, context_id: str) -> Optional[ExecutionContext]:
        path = self._path(context_id)
        if not path.exists():
            return None
        return ExecutionContext.model_validate_json(path.read_text(encoding="utf-8"))

    def list_contexts(self) -> list[ExecutionContext]:
        result: list[ExecutionContext] = []
        for path in sorted(self.base_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                result.append(ExecutionContext.model_validate_json(path.read_text(encoding="utf-8")))
            except Exception:
                continue
        return result

    def delete_context(self, context_id: str) -> bool:
        path = self._path(context_id)
        if not path.exists():
            return False
        path.unlink()
        return True

    def set_status(self, context_id: str, status: ContextStatus) -> Optional[ExecutionContext]:
        ctx = self.get_context(context_id)
        if not ctx:
            return None
        ctx.status = status
        ctx.updated_at = datetime.utcnow()
        self._save(ctx)
        return ctx

    def save_preflight(self, context_id: str, preflight: PreflightResult) -> Optional[ExecutionContext]:
        ctx = self.get_context(context_id)
        if not ctx:
            return None
        ctx.last_preflight = preflight
        ctx.status = ContextStatus.READY if preflight.status.value == "ready" else ContextStatus.INVALID
        ctx.updated_at = datetime.utcnow()
        self._save(ctx)
        return ctx

    def _path(self, context_id: str) -> Path:
        return self.base_dir / f"{context_id}.json"

    def _save(self, ctx: ExecutionContext) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._path(ctx.context_id).write_text(ctx.model_dump_json(indent=2), encoding="utf-8")


context_store = ContextStore(settings.contexts_base_dir)
