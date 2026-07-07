"""Session artifact filesystem manager."""

import json
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.config import settings
from app.models.session import SessionMeta, StageInfo, StageStatus


class SessionStore:
    """Manages ~/.mc4ros2/sessions/{id}/ directories and session.json metadata."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Session CRUD
    # ------------------------------------------------------------------

    def create_session(
        self,
        name: Optional[str] = None,
        workspace_path: Optional[str] = None,
    ) -> SessionMeta:
        session_id = str(uuid.uuid4())
        now = datetime.utcnow()
        meta = SessionMeta(
            session_id=session_id,
            name=name,
            workspace_path=workspace_path,
            created_at=now,
            updated_at=now,
        )
        # Create stage subdirectories
        for stage in ("A", "B", "C", "D", "export"):
            (self.base_dir / session_id / stage).mkdir(parents=True, exist_ok=True)
        self._save_meta(meta)
        return meta

    def get_session(self, session_id: str) -> Optional[SessionMeta]:
        path = self._meta_path(session_id)
        if not path.exists():
            return None
        return SessionMeta.model_validate_json(path.read_text())

    def list_sessions(self) -> list[SessionMeta]:
        sessions = []
        for d in sorted(self.base_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if d.is_dir():
                meta = self.get_session(d.name)
                if meta:
                    sessions.append(meta)
        return sessions

    def delete_session(self, session_id: str) -> bool:
        session_dir = self.base_dir / session_id
        if not session_dir.exists():
            return False
        shutil.rmtree(session_dir)
        return True

    def set_workspace_path(self, session_id: str, workspace_path: Optional[str]) -> Optional[SessionMeta]:
        meta = self.get_session(session_id)
        if not meta:
            return None
        meta.workspace_path = workspace_path
        meta.updated_at = datetime.utcnow()
        self._save_meta(meta)
        return meta

    def set_context_id(self, session_id: str, context_id: Optional[str]) -> Optional[SessionMeta]:
        meta = self.get_session(session_id)
        if not meta:
            return None
        meta.context_id = context_id
        meta.updated_at = datetime.utcnow()
        self._save_meta(meta)
        return meta

    # ------------------------------------------------------------------
    # Stage status helpers
    # ------------------------------------------------------------------

    def update_stage_status(
        self,
        session_id: str,
        stage: str,
        status: str,
        error: Optional[str] = None,
    ) -> None:
        meta = self.get_session(session_id)
        if not meta:
            return
        stage_info = meta.stages.get(stage, StageInfo())
        stage_info.status = StageStatus(status)
        if status == "running":
            stage_info.started_at = datetime.utcnow()
            # Clear stale failure message when a stage is retried.
            stage_info.error = None
        elif status in ("complete", "failed", "cancelled"):
            stage_info.finished_at = datetime.utcnow()
            if stage_info.started_at:
                stage_info.duration_sec = (
                    stage_info.finished_at - stage_info.started_at
                ).total_seconds()
            if status in ("complete", "cancelled"):
                # Keep stage status and error field consistent.
                stage_info.error = None
        if error:
            stage_info.error = error
        meta.stages[stage] = stage_info
        meta.updated_at = datetime.utcnow()
        meta.readiness_pct = self._compute_readiness(meta)
        self._save_meta(meta)

    # ------------------------------------------------------------------
    # Path helpers
    # ------------------------------------------------------------------

    def get_stage_dir(self, session_id: str, stage: str) -> Path:
        return self.base_dir / session_id / stage

    def get_session_dir(self, session_id: str) -> Path:
        return self.base_dir / session_id

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _meta_path(self, session_id: str) -> Path:
        return self.base_dir / session_id / "session.json"

    def _save_meta(self, meta: SessionMeta) -> None:
        path = self._meta_path(meta.session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(meta.model_dump_json(indent=2), encoding="utf-8")

    @staticmethod
    def _compute_readiness(meta: SessionMeta) -> int:
        weights = {"A": 30, "B": 15, "C": 35, "D": 20}
        total = 0
        for stage, weight in weights.items():
            if meta.stages.get(stage, StageInfo()).status == StageStatus.COMPLETE:
                total += weight
        return total


# Module-level singleton
session_store = SessionStore(settings.sessions_base_dir)
