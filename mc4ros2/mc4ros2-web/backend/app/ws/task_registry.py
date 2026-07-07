"""Registry for tracking cancellable asyncio.Task objects per session/stage."""

import asyncio
from typing import Optional


class TaskRegistry:
    """Maps (session_id, stage) → asyncio.Task so cancel endpoints can stop them."""

    def __init__(self) -> None:
        self._tasks: dict[tuple[str, str], asyncio.Task] = {}

    def register(self, session_id: str, stage: str, task: asyncio.Task) -> None:
        key = (session_id, stage)
        existing = self._tasks.get(key)
        if existing and not existing.done():
            existing.cancel()
        self._tasks[key] = task

    def get(self, session_id: str, stage: str) -> Optional[asyncio.Task]:
        return self._tasks.get((session_id, stage))

    def cancel(self, session_id: str, stage: str) -> bool:
        """Request cancellation. Returns True if a running task was found."""
        task = self._tasks.get((session_id, stage))
        if task and not task.done():
            task.cancel()
            return True
        return False

    def remove(self, session_id: str, stage: str) -> None:
        self._tasks.pop((session_id, stage), None)


# Module-level singleton used by all routers
task_registry = TaskRegistry()
