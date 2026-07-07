"""Session and stage status models."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class StageStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETE = "complete"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


class StageInfo(BaseModel):
    status: StageStatus = StageStatus.PENDING
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    error: Optional[str] = None
    duration_sec: Optional[float] = None


class SessionMeta(BaseModel):
    session_id: str
    name: Optional[str] = None
    workspace_path: Optional[str] = None
    context_id: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    stages: dict[str, StageInfo] = Field(default_factory=lambda: {
        "A": StageInfo(),
        "B": StageInfo(),
        "C": StageInfo(),
        "D": StageInfo(),
        "export": StageInfo(),
    })
    readiness_pct: int = 0


class CreateSessionRequest(BaseModel):
    name: Optional[str] = None
    workspace_path: Optional[str] = None


class BindSessionContextRequest(BaseModel):
    context_id: Optional[str] = None
