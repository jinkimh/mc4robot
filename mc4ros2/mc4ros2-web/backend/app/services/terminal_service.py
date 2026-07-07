"""PTY terminal session manager."""

from __future__ import annotations

import asyncio
import fcntl
import json
import os
import pty
import shlex
import signal
import struct
import subprocess
import termios
import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.config import settings
from app.artifacts.context_store import context_store
from app.models.terminal import TerminalInfo, TerminalStatus


def _utcnow() -> datetime:
    return datetime.utcnow()


@dataclass
class _TerminalSession:
    terminal_id: str
    context_id: str
    name: str
    cwd: str
    status: TerminalStatus
    created_at: datetime
    updated_at: datetime
    pid: Optional[int] = None
    exit_code: Optional[int] = None
    master_fd: Optional[int] = None
    process: Optional[subprocess.Popen] = None
    loop: Optional[asyncio.AbstractEventLoop] = None
    subscribers: list[asyncio.Queue] = field(default_factory=list)
    output_chunks: deque[str] = field(default_factory=lambda: deque(maxlen=2000))
    output_lines: deque[str] = field(default_factory=lambda: deque(maxlen=4000))
    done_event: threading.Event = field(default_factory=threading.Event)
    reader_thread: Optional[threading.Thread] = None


def _build_shell_bootstrap(
    *,
    ros_setup: str,
    overlay_setup: str,
    extra_setups: list[str],
    cwd: str,
    command: Optional[str],
) -> str:
    scripts = [ros_setup, *extra_setups, overlay_setup]
    source_line = " && ".join(f"source {shlex.quote(s)}" for s in scripts)
    cd_line = f"cd {shlex.quote(cwd)}"
    if command and command.strip():
        return f"{source_line} && {cd_line} && {command}"
    return f"{source_line} && {cd_line} && exec bash -i"


def _set_winsize(fd: int, rows: int, cols: int) -> None:
    packed = struct.pack("HHHH", rows, cols, 0, 0)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, packed)


class TerminalService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, _TerminalSession] = {}
        self._state_dir = settings.sessions_base_dir / "_system"
        self._state_path = self._state_dir / "terminals_state.json"
        self._state_dir.mkdir(parents=True, exist_ok=True)
        self._load_state_locked()

    def initialize_runtime(self) -> None:
        """Recover runtime state after backend restart.

        Open/closing sessions are marked closed and corresponding process groups
        are terminated as a safety cleanup step.
        """
        with self._lock:
            changed = False
            for s in self._sessions.values():
                if s.status in (TerminalStatus.OPEN, TerminalStatus.CLOSING):
                    if s.pid:
                        self._terminate_process_group(s.pid)
                    s.status = TerminalStatus.CLOSED
                    if s.exit_code is None:
                        s.exit_code = -2
                    s.process = None
                    s.master_fd = None
                    s.updated_at = _utcnow()
                    s.done_event.set()
                    changed = True
            if changed:
                self._save_state_locked()

    def create_terminal(
        self,
        *,
        context_id: str,
        name: str,
        cwd: Optional[str],
        cols: int,
        rows: int,
        command: Optional[str],
        loop: asyncio.AbstractEventLoop,
    ) -> TerminalInfo:
        ctx = context_store.get_context(context_id)
        if not ctx:
            raise ValueError(f"Context not found: {context_id}")
        terminal_id = str(uuid.uuid4())
        effective_cwd = cwd or ctx.cwd or str(Path.home())
        now = _utcnow()
        master_fd, slave_fd = pty.openpty()
        _set_winsize(slave_fd, rows=max(1, rows), cols=max(20, cols))
        shell_bootstrap = _build_shell_bootstrap(
            ros_setup=ctx.ros_setup,
            overlay_setup=ctx.overlay_setup,
            extra_setups=list(ctx.extra_setups),
            cwd=effective_cwd,
            command=command,
        )
        env = os.environ.copy()
        env["ROS_DOMAIN_ID"] = str(ctx.ros_domain_id)
        if ctx.rmw_implementation:
            env["RMW_IMPLEMENTATION"] = ctx.rmw_implementation
        proc = subprocess.Popen(
            ["bash", "-lc", shell_bootstrap],
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            cwd=effective_cwd,
            env=env,
            close_fds=True,
            start_new_session=True,
        )
        os.close(slave_fd)
        session = _TerminalSession(
            terminal_id=terminal_id,
            context_id=context_id,
            name=name,
            cwd=effective_cwd,
            status=TerminalStatus.OPEN,
            created_at=now,
            updated_at=now,
            pid=proc.pid,
            master_fd=master_fd,
            process=proc,
            loop=loop,
        )
        with self._lock:
            self._sessions[terminal_id] = session
            self._save_state_locked()
        reader = threading.Thread(
            target=self._reader_loop,
            args=(terminal_id,),
            name=f"pty-reader-{terminal_id[:8]}",
            daemon=True,
        )
        session.reader_thread = reader
        reader.start()
        return self._to_info(session)

    def list_terminals(self) -> list[TerminalInfo]:
        with self._lock:
            return [self._to_info(s) for s in self._sessions.values()]

    def get_terminal(self, terminal_id: str) -> Optional[TerminalInfo]:
        with self._lock:
            s = self._sessions.get(terminal_id)
            return self._to_info(s) if s else None

    def write_stdin(self, terminal_id: str, data: str) -> None:
        with self._lock:
            s = self._sessions.get(terminal_id)
            if not s or s.master_fd is None:
                raise ValueError(f"Terminal not found: {terminal_id}")
            fd = s.master_fd
        os.write(fd, data.encode("utf-8", errors="ignore"))

    def resize(self, terminal_id: str, cols: int, rows: int) -> None:
        with self._lock:
            s = self._sessions.get(terminal_id)
            if not s or s.master_fd is None:
                raise ValueError(f"Terminal not found: {terminal_id}")
            fd = s.master_fd
            s.updated_at = _utcnow()
            self._save_state_locked()
        _set_winsize(fd, rows=max(1, rows), cols=max(20, cols))

    def close_terminal(self, terminal_id: str) -> None:
        with self._lock:
            s = self._sessions.get(terminal_id)
            if not s:
                return
            s.status = TerminalStatus.CLOSING
            s.updated_at = _utcnow()
            proc = s.process
            fd = s.master_fd
            self._save_state_locked()
        if proc and proc.poll() is None:
            proc.terminate()
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        # Recovered terminal sessions may not have a live proc/fd.
        if not proc and fd is None:
            with self._lock:
                s2 = self._sessions.get(terminal_id)
                if s2:
                    s2.status = TerminalStatus.CLOSED
                    if s2.exit_code is None:
                        s2.exit_code = -2
                    s2.updated_at = _utcnow()
                    s2.done_event.set()
                    self._save_state_locked()

    def subscribe(self, terminal_id: str) -> asyncio.Queue:
        with self._lock:
            s = self._sessions.get(terminal_id)
            if not s:
                raise ValueError(f"Terminal not found: {terminal_id}")
            q: asyncio.Queue = asyncio.Queue(maxsize=500)
            s.subscribers.append(q)
            snapshot = "".join(s.output_chunks)
            if snapshot:
                q.put_nowait({"type": "snapshot", "data": snapshot})
            if s.status == TerminalStatus.CLOSED:
                q.put_nowait({"type": "exit", "exit_code": s.exit_code})
            return q

    def unsubscribe(self, terminal_id: str, queue: asyncio.Queue) -> None:
        with self._lock:
            s = self._sessions.get(terminal_id)
            if not s:
                return
            if queue in s.subscribers:
                s.subscribers.remove(queue)

    async def wait_for_exit(self, terminal_id: str, timeout_sec: Optional[float] = None) -> Optional[int]:
        with self._lock:
            s = self._sessions.get(terminal_id)
            if not s:
                return None
            done_event = s.done_event
        ok = await asyncio.to_thread(done_event.wait, timeout_sec)
        if not ok:
            return None
        with self._lock:
            s2 = self._sessions.get(terminal_id)
            return s2.exit_code if s2 else None

    def get_tail_lines(self, terminal_id: str, limit: int = 10) -> list[str]:
        with self._lock:
            s = self._sessions.get(terminal_id)
            if not s:
                return []
            lines = list(s.output_lines)
        return lines[-max(1, limit):]

    def _reader_loop(self, terminal_id: str) -> None:
        while True:
            with self._lock:
                s = self._sessions.get(terminal_id)
                if not s or s.master_fd is None:
                    return
                fd = s.master_fd
                loop = s.loop
            try:
                data = os.read(fd, 4096)
                if not data:
                    break
                text = data.decode("utf-8", errors="replace")
            except OSError:
                break

            with self._lock:
                s = self._sessions.get(terminal_id)
                if not s:
                    break
                s.output_chunks.append(text)
                for line in text.splitlines():
                    s.output_lines.append(line)
                s.updated_at = _utcnow()
                subscribers = list(s.subscribers)

            if loop:
                for q in subscribers:
                    loop.call_soon_threadsafe(self._safe_queue_put, q, {"type": "output", "data": text})

        with self._lock:
            s = self._sessions.get(terminal_id)
            if not s:
                return
            proc = s.process
            exit_code = None
            if proc:
                try:
                    exit_code = proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        exit_code = proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        exit_code = proc.wait(timeout=2)
            s.exit_code = exit_code
            s.status = TerminalStatus.CLOSED
            s.updated_at = _utcnow()
            subscribers = list(s.subscribers)
            loop = s.loop
            fd = s.master_fd
            s.master_fd = None
            s.done_event.set()
            self._save_state_locked()
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if loop:
            for q in subscribers:
                loop.call_soon_threadsafe(self._safe_queue_put, q, {"type": "exit", "exit_code": exit_code})

    @staticmethod
    def _safe_queue_put(q: asyncio.Queue, item: dict) -> None:
        try:
            q.put_nowait(item)
        except asyncio.QueueFull:
            try:
                _ = q.get_nowait()
            except Exception:
                pass
            try:
                q.put_nowait(item)
            except Exception:
                pass

    @staticmethod
    def _to_info(s: Optional[_TerminalSession]) -> TerminalInfo:
        if not s:
            raise ValueError("Terminal session missing")
        return TerminalInfo(
            terminal_id=s.terminal_id,
            context_id=s.context_id,
            name=s.name,
            cwd=s.cwd,
            status=s.status,
            pid=s.pid,
            exit_code=s.exit_code,
            created_at=s.created_at,
            updated_at=s.updated_at,
        )

    @staticmethod
    def _terminate_process_group(pid: int) -> None:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        except PermissionError:
            return
        try:
            os.killpg(pid, signal.SIGTERM)
        except Exception:
            try:
                os.kill(pid, signal.SIGTERM)
            except Exception:
                pass

    def _save_state_locked(self) -> None:
        payload = {
            "version": 1,
            "terminals": [
                {
                    "terminal_id": s.terminal_id,
                    "context_id": s.context_id,
                    "name": s.name,
                    "cwd": s.cwd,
                    "status": s.status.value,
                    "pid": s.pid,
                    "exit_code": s.exit_code,
                    "created_at": s.created_at.isoformat(),
                    "updated_at": s.updated_at.isoformat(),
                }
                for s in self._sessions.values()
            ],
        }
        tmp = self._state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self._state_path)

    def _load_state_locked(self) -> None:
        if not self._state_path.exists():
            return
        try:
            payload = json.loads(self._state_path.read_text(encoding="utf-8"))
        except Exception:
            return
        rows = payload.get("terminals", [])
        for row in rows:
            try:
                terminal_id = str(row["terminal_id"])
                status = TerminalStatus(str(row.get("status", TerminalStatus.CLOSED.value)))
                created_at = datetime.fromisoformat(str(row.get("created_at")))
                updated_at = datetime.fromisoformat(str(row.get("updated_at")))
            except Exception:
                continue
            s = _TerminalSession(
                terminal_id=terminal_id,
                context_id=str(row.get("context_id", "")),
                name=str(row.get("name", "terminal")),
                cwd=str(row.get("cwd", str(Path.home()))),
                status=status,
                created_at=created_at,
                updated_at=updated_at,
                pid=row.get("pid"),
                exit_code=row.get("exit_code"),
            )
            if status == TerminalStatus.CLOSED:
                s.done_event.set()
            self._sessions[terminal_id] = s


terminal_service = TerminalService()
