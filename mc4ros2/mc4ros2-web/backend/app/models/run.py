"""Run profile/orchestrator API models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class RunState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class RunErrorType(str, Enum):
    ENVIRONMENT = "environment"
    COMMAND = "command"
    PERMISSION = "permission"
    HEALTH = "health"


class ProfileCommand(BaseModel):
    command_id: str
    cmd: str
    terminal_name: str
    restart_policy: str = "never"
    depends_on: list[str] = Field(default_factory=list)


class ProfileHealthCheck(BaseModel):
    cmd: str


class RunProfile(BaseModel):
    profile_id: str
    name: str
    commands: list[ProfileCommand] = Field(default_factory=list)
    health_checks: list[ProfileHealthCheck] = Field(default_factory=list)


class CreateRunRequest(BaseModel):
    context_id: str
    session_id: Optional[str] = None
    profile_id: str
    args: dict[str, Any] = Field(default_factory=dict)


class RunInfo(BaseModel):
    run_id: str
    context_id: str
    session_id: Optional[str] = None
    profile_id: str
    status: RunState
    created_at: datetime
    updated_at: datetime
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    terminal_ids: list[str] = Field(default_factory=list)
    error_type: Optional[RunErrorType] = None
    failed_stage: Optional[str] = None
    failed_command: Optional[str] = None
    stderr_preview: list[str] = Field(default_factory=list)
    message: Optional[str] = None
