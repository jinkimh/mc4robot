"""Execution context models for ROS/tracing environment binding."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ContextStatus(str, Enum):
    IDLE = "idle"
    VALIDATING = "validating"
    READY = "ready"
    INVALID = "invalid"


class PreflightCheckStatus(str, Enum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"


class PreflightStatus(str, Enum):
    READY = "ready"
    INVALID = "invalid"


class PreflightRequest(BaseModel):
    check_ros2_cli: bool = True
    check_tracing: bool = True
    check_lttng: bool = True
    check_graph: bool = True


class PreflightResult(BaseModel):
    status: PreflightStatus
    checks: dict[str, PreflightCheckStatus] = Field(default_factory=dict)
    messages: list[str] = Field(default_factory=list)
    checked_at: datetime = Field(default_factory=datetime.utcnow)


class ExecutionContextCreate(BaseModel):
    name: str
    ros_setup: str = "/opt/ros/humble/setup.bash"
    overlay_setup: str
    extra_setups: list[str] = Field(default_factory=list)
    ros_domain_id: int = 0
    rmw_implementation: Optional[str] = None
    cwd: Optional[str] = None


class ExecutionContext(BaseModel):
    context_id: str
    name: str
    ros_setup: str
    overlay_setup: str
    extra_setups: list[str] = Field(default_factory=list)
    ros_domain_id: int = 0
    rmw_implementation: Optional[str] = None
    cwd: Optional[str] = None
    status: ContextStatus = ContextStatus.IDLE
    last_preflight: Optional[PreflightResult] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
