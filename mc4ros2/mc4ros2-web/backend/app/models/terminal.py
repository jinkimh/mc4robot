"""Embedded terminal (PTY) API models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class TerminalStatus(str, Enum):
    OPEN = "open"
    CLOSING = "closing"
    CLOSED = "closed"


class CreateTerminalRequest(BaseModel):
    context_id: str
    name: str = "terminal"
    cwd: Optional[str] = None
    cols: int = 120
    rows: int = 32
    command: Optional[str] = None


class TerminalStdinRequest(BaseModel):
    data: str = Field(default="", description="raw stdin text to write")


class TerminalResizeRequest(BaseModel):
    cols: int = 120
    rows: int = 32


class TerminalInfo(BaseModel):
    terminal_id: str
    context_id: str
    name: str
    cwd: str
    status: TerminalStatus
    pid: Optional[int] = None
    exit_code: Optional[int] = None
    created_at: datetime
    updated_at: datetime
