"""Run profile orchestrator router (MVP)."""

from __future__ import annotations

import asyncio
import json
import shlex
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, PlainTextResponse

from app.config import settings
from app.artifacts.context_store import context_store
from app.artifacts.store import session_store
from app.models.context import ContextStatus
from app.models.run import (
    CreateRunRequest,
    RunErrorType,
    RunInfo,
    RunProfile,
    RunState,
)
from app.services.context_preflight import run_context_preflight
from app.services.run_profiles import built_in_profiles, profile_by_id
from app.services.terminal_service import terminal_service

router = APIRouter(tags=["runs"])

_RUNS: dict[str, RunInfo] = {}
_RUN_TASKS: dict[str, asyncio.Task] = {}
_RUN_CANCEL: dict[str, asyncio.Event] = {}
_RUN_STATE_DIR = settings.sessions_base_dir / "_system"
_RUN_STATE_PATH = _RUN_STATE_DIR / "runs_state.json"
_RUN_ARTIFACTS_DIR = settings.sessions_base_dir / "_runs"
_RUN_STATE_DIR.mkdir(parents=True, exist_ok=True)
_RUN_ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)


def _now() -> datetime:
    return datetime.utcnow()


def _run_dir(run_id: str) -> Path:
    d = _RUN_ARTIFACTS_DIR / run_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _append_run_log(run_id: str, message: str) -> None:
    ts = _now().isoformat()
    log_path = _run_dir(run_id) / "run.log"
    with log_path.open("a", encoding="utf-8") as f:
        f.write(f"[{ts}] {message}\n")


def _persist_run_info(run: RunInfo) -> None:
    _write_json(_run_dir(run.run_id) / "run.json", run.model_dump(mode="json"))


def _persist_run_state() -> None:
    payload = {
        "version": 1,
        "runs": [r.model_dump(mode="json") for r in _RUNS.values()],
    }
    _write_json(_RUN_STATE_PATH, payload)


def _load_run_state() -> None:
    if not _RUN_STATE_PATH.exists():
        return
    try:
        payload = json.loads(_RUN_STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return
    for row in payload.get("runs", []):
        try:
            run = RunInfo.model_validate(row)
        except Exception:
            continue
        _RUNS[run.run_id] = run
        _RUN_CANCEL[run.run_id] = asyncio.Event()


def _recover_incomplete_runs() -> None:
    changed = False
    for run in _RUNS.values():
        if run.status in (RunState.QUEUED, RunState.RUNNING):
            run.status = RunState.FAILED
            run.error_type = RunErrorType.ENVIRONMENT
            run.failed_stage = "backend_restart"
            run.message = "Run interrupted by backend restart. Please retry."
            if run.finished_at is None:
                run.finished_at = _now()
            run.updated_at = _now()
            _append_run_log(run.run_id, run.message)
            _persist_run_info(run)
            changed = True
    if changed:
        _persist_run_state()


def initialize_run_runtime() -> None:
    _load_run_state()
    _recover_incomplete_runs()


def _stderr_first_10(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()][:10]


def _classify_error(stderr_lines: list[str]) -> RunErrorType:
    joined = "\n".join(stderr_lines).lower()
    if "permission denied" in joined or "operation not permitted" in joined:
        return RunErrorType.PERMISSION
    if (
        "no such file or directory" in joined
        or "source:" in joined
        or "not found" in joined
        or "tracing disabled" in joined
    ):
        return RunErrorType.ENVIRONMENT
    return RunErrorType.COMMAND


def _render_template(template: str, args: dict[str, Any]) -> str:
    class _Safe(dict):
        def __missing__(self, key):
            raise KeyError(key)

    return template.format_map(_Safe(args))


def _build_health_shell(context_id: str, cmd: str) -> list[str]:
    ctx = context_store.get_context(context_id)
    if not ctx:
        raise RuntimeError(f"Context not found: {context_id}")
    scripts = [ctx.ros_setup, *ctx.extra_setups, ctx.overlay_setup]
    source = " && ".join(f"source {shlex.quote(p)}" for p in scripts)
    cwd = shlex.quote(ctx.cwd or str("/tmp"))
    return ["bash", "-lc", f"{source} && cd {cwd} && {cmd}"]


def _parse_restart_policy(policy: str) -> tuple[str, int]:
    raw = (policy or "never").strip().lower()
    if raw == "never":
        return ("never", 0)
    if raw.startswith("on_failure"):
        parts = raw.split(":", 1)
        if len(parts) == 1:
            return ("on_failure", 1)
        try:
            return ("on_failure", max(0, int(parts[1])))
        except ValueError:
            return ("on_failure", 1)
    return ("never", 0)


def _snapshot_context_env(run_id: str, req: CreateRunRequest, profile: RunProfile) -> None:
    ctx = context_store.get_context(req.context_id)
    if not ctx:
        return
    payload = {
        "run_id": run_id,
        "session_id": req.session_id,
        "context_id": req.context_id,
        "profile_id": profile.profile_id,
        "profile_name": profile.name,
        "created_at": _now().isoformat(),
        "ros_setup": ctx.ros_setup,
        "overlay_setup": ctx.overlay_setup,
        "extra_setups": list(ctx.extra_setups),
        "cwd": ctx.cwd,
        "ros_domain_id": ctx.ros_domain_id,
        "rmw_implementation": ctx.rmw_implementation,
        "args": req.args,
    }
    _write_json(_run_dir(run_id) / "env_snapshot.json", payload)


def _persist_preflight_result(run_id: str, preflight: Any) -> None:
    try:
        payload = preflight.model_dump(mode="json")
    except Exception:
        payload = {"raw": str(preflight)}
    _write_json(_run_dir(run_id) / "preflight.json", payload)


def _save_run(run: RunInfo, log_message: str | None = None) -> None:
    run.updated_at = _now()
    _persist_run_info(run)
    _persist_run_state()
    if log_message:
        _append_run_log(run.run_id, log_message)


async def _execute_run(run_id: str, req: CreateRunRequest, profile: RunProfile) -> None:
    run = _RUNS[run_id]
    cancel_event = _RUN_CANCEL[run_id]
    run.status = RunState.RUNNING
    run.started_at = _now()
    _snapshot_context_env(run_id, req, profile)
    _save_run(run, f"run started: profile={profile.profile_id} context={req.context_id}")

    ctx = context_store.get_context(req.context_id)
    if not ctx:
        run.status = RunState.FAILED
        run.error_type = RunErrorType.ENVIRONMENT
        run.failed_stage = "context_lookup"
        run.message = f"Context not found: {req.context_id}"
        run.finished_at = _now()
        _save_run(run, run.message)
        return
    if ctx.status != ContextStatus.READY:
        run.status = RunState.FAILED
        run.error_type = RunErrorType.ENVIRONMENT
        run.failed_stage = "context_status"
        run.message = f"Context '{ctx.name}' is {ctx.status.value}"
        run.finished_at = _now()
        _save_run(run, run.message)
        return

    try:
        preflight = await asyncio.wait_for(
            asyncio.to_thread(run_context_preflight, req.context_id),
            timeout=35,
        )
    except asyncio.TimeoutError:
        run.status = RunState.FAILED
        run.error_type = RunErrorType.ENVIRONMENT
        run.failed_stage = "preflight"
        run.message = "preflight timeout"
        run.finished_at = _now()
        _save_run(run, run.message)
        return
    _persist_preflight_result(run_id, preflight)
    if preflight.status.value != "ready":
        run.status = RunState.FAILED
        run.error_type = RunErrorType.ENVIRONMENT
        run.failed_stage = "preflight"
        failed_checks = [
            k for k, v in preflight.checks.items() if getattr(v, "value", str(v)) == "fail"
        ]
        run.message = f"preflight failed: {', '.join(failed_checks) if failed_checks else 'unknown'}"
        run.stderr_preview = preflight.messages[:10]
        run.finished_at = _now()
        _save_run(run, run.message)
        return

    completed_cmds: set[str] = set()
    cmd_args = {
        "script_path": "/home/jin/ros2_prj/rl_f1tenth/run_best_sim.sh",
        "run_args": "--checkpoint-dir checkpoints/lookahead/highspeed_v1_3lap/best --vgain 0.8 --max-speed 6.8 --offtrack-threshold 1.8 --offtrack-hold-steps 12",
        **(req.args or {}),
    }

    for cmd in profile.commands:
        if cancel_event.is_set():
            run.status = RunState.CANCELLED
            run.finished_at = _now()
            _save_run(run, "run cancelled before command execution")
            return
        missing_dep = [d for d in cmd.depends_on if d not in completed_cmds]
        if missing_dep:
            run.status = RunState.FAILED
            run.error_type = RunErrorType.COMMAND
            run.failed_stage = "depends_on"
            run.failed_command = cmd.cmd
            run.message = f"dependency not satisfied: {', '.join(missing_dep)}"
            run.finished_at = _now()
            _save_run(run, run.message)
            return

        try:
            resolved_cmd = _render_template(cmd.cmd, cmd_args)
        except KeyError as exc:
            run.status = RunState.FAILED
            run.error_type = RunErrorType.COMMAND
            run.failed_stage = "render_command"
            run.failed_command = cmd.cmd
            run.message = f"missing arg: {exc}"
            run.finished_at = _now()
            _save_run(run, run.message)
            return

        restart_mode, max_retries = _parse_restart_policy(cmd.restart_policy)
        attempt = 0
        _append_run_log(run_id, f"command start: {cmd.command_id} -> {resolved_cmd}")
        while True:
            if cancel_event.is_set():
                run.status = RunState.CANCELLED
                run.finished_at = _now()
                _save_run(run, f"run cancelled during command: {cmd.command_id}")
                return

            loop = asyncio.get_running_loop()
            try:
                term = terminal_service.create_terminal(
                    context_id=req.context_id,
                    name=cmd.terminal_name,
                    cwd=ctx.cwd,
                    cols=140,
                    rows=36,
                    command=resolved_cmd,
                    loop=loop,
                )
            except Exception as exc:
                run.status = RunState.FAILED
                run.error_type = RunErrorType.ENVIRONMENT
                run.failed_stage = "create_terminal"
                run.failed_command = resolved_cmd
                run.message = str(exc)
                run.finished_at = _now()
                _save_run(run, f"failed creating terminal for {cmd.command_id}: {exc}")
                return

            run.terminal_ids.append(term.terminal_id)
            _save_run(run, f"terminal created: {term.terminal_id} ({cmd.command_id})")
            exit_code = await terminal_service.wait_for_exit(term.terminal_id, timeout_sec=None)
            if exit_code in (0, None):
                _append_run_log(run_id, f"command done: {cmd.command_id} exit={exit_code}")
                break

            preview = terminal_service.get_tail_lines(term.terminal_id, 10)
            should_retry = restart_mode == "on_failure" and attempt < max_retries
            if should_retry:
                attempt += 1
                run.message = (
                    f"command failed (code {exit_code}), retrying {attempt}/{max_retries}: "
                    f"{cmd.command_id}"
                )
                _save_run(run, run.message)
                continue

            run.status = RunState.FAILED
            run.error_type = _classify_error(preview)
            run.failed_stage = "command"
            run.failed_command = resolved_cmd
            run.stderr_preview = preview
            run.message = f"command exited with code {exit_code}"
            run.finished_at = _now()
            _save_run(run, f"{run.message} ({cmd.command_id})")
            return
        completed_cmds.add(cmd.command_id)

    for hc in profile.health_checks:
        if cancel_event.is_set():
            run.status = RunState.CANCELLED
            run.finished_at = _now()
            _save_run(run, "run cancelled before health check")
            return
        cmdline = _build_health_shell(req.context_id, hc.cmd)
        _append_run_log(run_id, f"health_check start: {hc.cmd}")
        proc = await asyncio.to_thread(
            subprocess.run,
            cmdline,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            stderr_lines = _stderr_first_10((proc.stderr or proc.stdout or "").strip())
            run.status = RunState.FAILED
            run.error_type = RunErrorType.HEALTH
            run.failed_stage = "health_check"
            run.failed_command = hc.cmd
            run.stderr_preview = stderr_lines
            run.message = f"health check failed (code={proc.returncode})"
            run.finished_at = _now()
            _save_run(run, run.message)
            return
        _append_run_log(run_id, f"health_check ok: {hc.cmd}")

    run.status = RunState.SUCCEEDED
    run.finished_at = _now()
    run.message = "run completed"
    _save_run(run, run.message)


@router.get("/api/runs/profiles", response_model=list[RunProfile])
async def list_profiles():
    return built_in_profiles()


@router.get("/api/runs", response_model=list[RunInfo])
async def list_runs(context_id: str | None = None, session_id: str | None = None):
    rows = list(_RUNS.values())
    if context_id:
        rows = [r for r in rows if r.context_id == context_id]
    if session_id:
        rows = [r for r in rows if r.session_id == session_id]
    rows.sort(key=lambda r: r.created_at, reverse=True)
    return rows


@router.post("/api/runs", response_model=RunInfo, status_code=201)
async def create_run(req: CreateRunRequest):
    profile = profile_by_id(req.profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail=f"Unknown profile: {req.profile_id}")
    ctx = context_store.get_context(req.context_id)
    if not ctx:
        raise HTTPException(status_code=404, detail=f"Context not found: {req.context_id}")
    if ctx.status != ContextStatus.READY:
        raise HTTPException(status_code=400, detail=f"Context '{ctx.name}' is {ctx.status.value}")
    if req.session_id:
        meta = session_store.get_session(req.session_id)
        if not meta:
            raise HTTPException(status_code=404, detail=f"Session not found: {req.session_id}")
        if meta.context_id and meta.context_id != req.context_id:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Run context mismatch: "
                    f"(session={meta.context_id}, request={req.context_id})"
                ),
            )
        if not meta.context_id:
            session_store.set_context_id(req.session_id, req.context_id)
    run_id = str(uuid.uuid4())
    info = RunInfo(
        run_id=run_id,
        context_id=req.context_id,
        session_id=req.session_id,
        profile_id=req.profile_id,
        status=RunState.QUEUED,
        created_at=_now(),
        updated_at=_now(),
    )
    _append_run_log(run_id, f"run queued: profile={req.profile_id}")
    _RUNS[run_id] = info
    _RUN_CANCEL[run_id] = asyncio.Event()
    _persist_run_info(info)
    _persist_run_state()
    task = asyncio.create_task(_execute_run(run_id, req, profile))
    _RUN_TASKS[run_id] = task
    return info


@router.get("/api/runs/{run_id}", response_model=RunInfo)
async def get_run(run_id: str):
    info = _RUNS.get(run_id)
    if not info:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    return info


@router.delete("/api/runs/{run_id}", status_code=204)
async def cancel_run(run_id: str):
    if run_id not in _RUNS:
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    _RUN_CANCEL[run_id].set()
    info = _RUNS[run_id]
    for terminal_id in info.terminal_ids:
        terminal_service.close_terminal(terminal_id)
    info.status = RunState.CANCELLED
    info.finished_at = _now()
    _save_run(info, "run cancelled by user request")


@router.get("/api/runs/{run_id}/artifacts")
async def list_run_artifacts(run_id: str):
    if run_id not in _RUNS and not (_RUN_ARTIFACTS_DIR / run_id).exists():
        raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
    run_dir = _RUN_ARTIFACTS_DIR / run_id
    files = []
    if run_dir.exists():
        for p in sorted(run_dir.iterdir()):
            if p.is_file():
                files.append({"name": p.name, "size_bytes": p.stat().st_size})
    return {"run_id": run_id, "files": files}


@router.get("/api/runs/{run_id}/artifacts/{name}")
async def get_run_artifact(run_id: str, name: str):
    if "/" in name or "\\" in name or name.startswith("."):
        raise HTTPException(status_code=400, detail="Invalid artifact name")
    run_dir = _RUN_ARTIFACTS_DIR / run_id
    path = run_dir / name
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail=f"Artifact not found: {name}")
    if path.suffix == ".json":
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            return JSONResponse(payload)
        except Exception:
            pass
    return PlainTextResponse(path.read_text(encoding="utf-8", errors="replace"))
