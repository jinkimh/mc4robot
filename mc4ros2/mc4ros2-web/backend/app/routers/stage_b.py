"""Stage B router: tracing session orchestration."""

import asyncio
import csv
import io
import json
import os
import re
import subprocess
import uuid
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np
import yaml

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.config import settings
from app.artifacts.context_store import context_store
from app.artifacts.store import session_store
from app.models.context import ContextStatus
from app.models.context import PreflightStatus
from app.models.stage_b import RunStageBRequest, ScenarioConfig, TRACEPOINT_SETS
from app.services.context_preflight import run_context_preflight
from app.stages.b_runner import run_stage_b
from app.stages.c_reducer import load_trace_callback_profiles
from app.ws.manager import log_relay, ws_manager
from app.ws.task_registry import task_registry

router = APIRouter(prefix="/api/session/{session_id}", tags=["stage-b"])

_PREFLIGHT_HISTORY_FILE = "preflight_history.json"
_PREFLIGHT_LATEST_FILE = "preflight_latest.json"
_PREFLIGHT_MAX_EVENTS = 200


def _build_ros_env(
    *,
    ros_domain_id: Optional[int] = None,
    rmw_implementation: Optional[str] = None,
) -> dict[str, str]:
    env = os.environ.copy()
    env["ROS_DOMAIN_ID"] = str(settings.ros_domain_id if ros_domain_id is None else ros_domain_id)
    if rmw_implementation:
        env["RMW_IMPLEMENTATION"] = rmw_implementation
    return env


def _normalize_preset(raw: str) -> str:
    if raw.startswith("TracepointPreset."):
        return raw.split(".", 1)[1].lower()
    return raw


def _infer_tracepoint_preset(tracepoints: list[str]) -> str:
    tset = set(tracepoints)
    if not tset:
        return "unknown"
    for key, expected in TRACEPOINT_SETS.items():
        if tset == set(expected):
            return key.value if hasattr(key, "value") else str(key)
    return "custom"


def _read_scenario_meta(scenario_dir: Path) -> dict:
    meta_path = scenario_dir / "scenario_meta.json"
    if not meta_path.exists():
        return {}
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _read_json_list(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
    except Exception:
        pass
    return []


def _safe_name(raw: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", (raw or "").strip())
    name = name.strip("-_.")
    return name or "scenario"


def _prepare_unique_scenarios(session_id: str, scenarios: list[ScenarioConfig]) -> list[ScenarioConfig]:
    stage_dir = session_store.get_stage_dir(session_id, "B")
    existing_names: set[str] = set()
    if stage_dir.exists():
        existing_names = {p.name for p in stage_dir.iterdir() if p.is_dir()}

    used_names = set(existing_names)
    normalized: list[ScenarioConfig] = []
    for scenario in scenarios:
        preset_raw = getattr(scenario.tracepoint_preset, "value", str(scenario.tracepoint_preset))
        base = f"{_safe_name(scenario.name)}__{_safe_name(preset_raw)}"
        candidate = base
        idx = 2
        while candidate in used_names:
            candidate = f"{base}_{idx}"
            idx += 1
        used_names.add(candidate)
        normalized.append(scenario.model_copy(update={"name": candidate}))
    return normalized


def _append_stage_b_runlog(session_id: str, msg: str) -> None:
    stage_dir = session_store.get_stage_dir(session_id, "B")
    stage_dir.mkdir(parents=True, exist_ok=True)
    log_path = stage_dir / "run.log"
    ts_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    try:
        with log_path.open("a", encoding="utf-8") as f:
            f.write(f"[{ts_ms}] [INFO] [PREFLIGHT] {msg}\n")
    except OSError:
        return


def _persist_preflight_event(session_id: str, event: dict[str, Any]) -> None:
    stage_dir = session_store.get_stage_dir(session_id, "B")
    stage_dir.mkdir(parents=True, exist_ok=True)
    history_path = stage_dir / _PREFLIGHT_HISTORY_FILE
    latest_path = stage_dir / _PREFLIGHT_LATEST_FILE

    history = _read_json_list(history_path)
    history.append(event)
    if len(history) > _PREFLIGHT_MAX_EVENTS:
        history = history[-_PREFLIGHT_MAX_EVENTS:]

    history_path.write_text(
        json.dumps(history, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    latest_path.write_text(
        json.dumps(event, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    failed = event.get("failed_checks", [])
    failed_text = ",".join(failed) if failed else "-"
    _append_stage_b_runlog(
        session_id,
        (
            f"mode={event.get('preflight_mode')} result={event.get('result_status')} "
            f"context={event.get('context_name') or event.get('context_id') or '-'} "
            f"failed_checks={failed_text}"
        ),
    )


def _run_ros2_list_cmd(args: list[str], ros_env: dict[str, str], timeout_sec: int = 8) -> list[str]:
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout_sec, env=ros_env)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "unknown error").strip()
        raise RuntimeError(f"{' '.join(args)} failed: {detail[:200]}")
    return sorted({line.strip() for line in result.stdout.splitlines() if line.strip()})


def _run_ros2_daemon_status(ros_env: dict[str, str], timeout_sec: int = 5) -> str:
    result = subprocess.run(
        ["ros2", "daemon", "status"],
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        env=ros_env,
    )
    output = (result.stdout or result.stderr or "").strip()
    return output or "unknown"


def _capture_runtime_entities(ros_env: dict[str, str]) -> dict:
    # Prefer direct graph query without daemon cache to reduce stale/empty reads.
    try:
        nodes = _run_ros2_list_cmd(
            ["ros2", "node", "list", "--no-daemon", "--spin-time", "1.5", "-a"],
            ros_env,
        )
    except Exception:
        nodes = _run_ros2_list_cmd(["ros2", "node", "list"], ros_env)

    try:
        topics = _run_ros2_list_cmd(
            ["ros2", "topic", "list", "--no-daemon", "--spin-time", "1.5", "--include-hidden-topics"],
            ros_env,
        )
    except Exception:
        topics = _run_ros2_list_cmd(["ros2", "topic", "list"], ros_env)
    daemon_status = _run_ros2_daemon_status(ros_env)
    ros_domain_id = ros_env.get("ROS_DOMAIN_ID", str(settings.ros_domain_id))
    warning = None
    default_topics = {"/rosout", "/parameter_events"}
    effective_nodes = [n for n in nodes if not n.startswith("/_ros2cli")]
    if len(effective_nodes) == 0 and set(topics).issubset(default_topics):
        warning = (
            "노드가 보이지 않습니다. backend와 대상 노드의 ROS_DOMAIN_ID/환경이 다를 수 있습니다."
        )
    return {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "nodes": nodes,
        "topics": topics,
        "node_count": len(nodes),
        "topic_count": len(topics),
        "ros_domain_id": ros_domain_id,
        "daemon_status": daemon_status,
        "warning": warning,
        "error": None,
    }


@router.post("/stage-b/run")
async def run_tracing(
    session_id: str,
    req: RunStageBRequest,
):
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    if not (session_store.get_stage_dir(session_id, "A") / "chains.yaml").exists():
        raise HTTPException(status_code=400, detail="Complete Stage A first")

    if meta.context_id and meta.context_id != req.context_id:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Stage B: context mismatch "
                f"(session={meta.context_id}, request={req.context_id})"
            ),
        )
    if not meta.context_id:
        session_store.set_context_id(session_id, req.context_id)
    context_id = req.context_id
    ros_domain_id: Optional[int] = None
    rmw_implementation: Optional[str] = None
    tracing_overlay_setup: Optional[str] = None
    setup_scripts: list[str] = []
    ttl_sec = max(0, int(req.preflight_ttl_sec))
    preflight_mode = "none"
    preflight_checked_at: Optional[str] = None
    preflight_checks: dict[str, str] = {}
    preflight_messages: list[str] = []
    preflight_failed_checks: list[str] = []
    preflight_event: dict[str, Any] = {
        "event_id": str(uuid.uuid4()),
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "session_id": session_id,
        "context_id": context_id,
        "context_name": None,
        "context_status_before": None,
        "auto_preflight": req.auto_preflight,
        "allow_cached_preflight": req.allow_cached_preflight,
        "preflight_ttl_sec": ttl_sec,
        "preflight_mode": "none",
        "preflight_checked_at": None,
        "result_status": "skipped",
        "checks": {},
        "messages": [],
        "failed_checks": [],
        "run_started": False,
        "error": None,
    }
    if context_id:
        ctx = context_store.get_context(context_id)
        if not ctx:
            preflight_event["result_status"] = "invalid"
            preflight_event["error"] = f"Context not found: {context_id}"
            _persist_preflight_event(session_id, preflight_event)
            raise HTTPException(status_code=404, detail=f"Context not found: {context_id}")
        preflight_event["context_name"] = ctx.name
        preflight_event["context_status_before"] = ctx.status.value
        if req.auto_preflight:
            use_cached = False
            cached = ctx.last_preflight
            if req.allow_cached_preflight and cached and cached.status == PreflightStatus.READY:
                age_sec = (datetime.utcnow() - cached.checked_at).total_seconds()
                if age_sec <= ttl_sec:
                    use_cached = True
                    preflight = cached
                    preflight_mode = "cached"
            if not use_cached:
                preflight = await asyncio.to_thread(run_context_preflight, context_id)
                preflight_mode = "ran"
            if preflight.status != PreflightStatus.READY:
                failed_checks = [
                    name for name, status in preflight.checks.items() if getattr(status, "value", str(status)) == "fail"
                ]
                hint_parts: list[str] = []
                if failed_checks:
                    hint_parts.append(f"failed checks: {', '.join(failed_checks)}")
                if preflight.messages and not failed_checks:
                    hint_parts.append(preflight.messages[-1])
                hint = " / ".join(hint_parts) if hint_parts else "preflight failed"
                preflight_event.update({
                    "preflight_mode": preflight_mode,
                    "preflight_checked_at": preflight.checked_at.isoformat(),
                    "result_status": "invalid",
                    "checks": {
                        name: getattr(status, "value", str(status))
                        for name, status in preflight.checks.items()
                    },
                    "messages": list(preflight.messages),
                    "failed_checks": list(failed_checks),
                    "error": f"Context '{ctx.name}' preflight failed: {hint}",
                })
                _persist_preflight_event(session_id, preflight_event)
                raise HTTPException(
                    status_code=400,
                    detail=f"Context '{ctx.name}' preflight failed: {hint}",
                )
            preflight_checked_at = preflight.checked_at.isoformat()
            preflight_checks = {
                name: getattr(status, "value", str(status))
                for name, status in preflight.checks.items()
            }
            preflight_messages = list(preflight.messages)
            preflight_failed_checks = [
                name for name, status in preflight.checks.items() if getattr(status, "value", str(status)) == "fail"
            ]
            # Reload latest context status after preflight persistence.
            ctx = context_store.get_context(context_id) or ctx
        elif ctx.status != ContextStatus.READY:
            detail = (
                f"Context '{ctx.name}' is {ctx.status.value}. "
                "Run preflight first and ensure status is ready."
            )
            preflight_event.update({
                "preflight_mode": "disabled",
                "result_status": "invalid",
                "error": detail,
            })
            _persist_preflight_event(session_id, preflight_event)
            raise HTTPException(
                status_code=400,
                detail=detail,
            )
        else:
            preflight_mode = "disabled"
            if ctx.last_preflight:
                preflight_checked_at = ctx.last_preflight.checked_at.isoformat()
                preflight_checks = {
                    name: getattr(status, "value", str(status))
                    for name, status in ctx.last_preflight.checks.items()
                }
                preflight_messages = list(ctx.last_preflight.messages)
                preflight_failed_checks = [
                    name
                    for name, status in ctx.last_preflight.checks.items()
                    if getattr(status, "value", str(status)) == "fail"
                ]
        preflight_event.update({
            "preflight_mode": preflight_mode,
            "preflight_checked_at": preflight_checked_at,
            "result_status": "ready",
            "checks": preflight_checks,
            "messages": preflight_messages,
            "failed_checks": preflight_failed_checks,
        })
        ros_domain_id = ctx.ros_domain_id
        rmw_implementation = ctx.rmw_implementation
        tracing_overlay_setup = ctx.overlay_setup
        setup_scripts = [ctx.ros_setup, *ctx.extra_setups]
    if not context_id:
        raise HTTPException(status_code=400, detail="Stage B: context_id is required")
    preflight_event["run_started"] = True
    _persist_preflight_event(session_id, preflight_event)

    queue: asyncio.Queue = asyncio.Queue()
    scenarios_for_run = _prepare_unique_scenarios(session_id, req.scenarios)

    async def _run():
        relay_task = asyncio.create_task(log_relay(session_id, queue, "B"))
        try:
            await run_stage_b(
                session_id,
                scenarios_for_run,
                queue,
                ros_domain_id=ros_domain_id,
                tracing_overlay_setup=tracing_overlay_setup,
                setup_scripts=setup_scripts,
                rmw_implementation=rmw_implementation,
            )
            session_store.update_stage_status(session_id, "B", "complete")
            await ws_manager.stage_complete(session_id, "B", 0)
        except asyncio.CancelledError:
            session_store.update_stage_status(session_id, "B", "cancelled")
        except Exception as exc:
            await ws_manager.stage_failed(session_id, "B", str(exc))
            session_store.update_stage_status(session_id, "B", "failed", error=str(exc))
        finally:
            await queue.put(None)
            relay_task.cancel()
            try:
                await relay_task
            except asyncio.CancelledError:
                pass
            task_registry.remove(session_id, "B")

    session_store.update_stage_status(session_id, "B", "running")
    task = asyncio.create_task(_run())
    task_registry.register(session_id, "B", task)
    return {
        "status": "started",
        "session_id": session_id,
        "scenario_count": len(scenarios_for_run),
        "context_id": context_id,
        "preflight_mode": preflight_mode,
        "preflight_checked_at": preflight_checked_at,
        "preflight_checks": preflight_checks,
        "preflight_ttl_sec": ttl_sec,
        "preflight_event_id": preflight_event["event_id"],
    }


@router.delete("/stage-b/run", status_code=204)
async def cancel_stage_b(session_id: str):
    """Cancel a running Stage B trace collection."""
    task_registry.cancel(session_id, "B")


@router.get("/stage-b/status")
async def stage_b_status(session_id: str):
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    stage = meta.stages.get("B")
    return stage if stage else {"status": "pending"}


@router.get("/stage-b/preflight-history")
async def preflight_history(session_id: str):
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    history_path = session_store.get_stage_dir(session_id, "B") / _PREFLIGHT_HISTORY_FILE
    return _read_json_list(history_path)


@router.get("/stage-b/runtime-live")
async def runtime_live(session_id: str, context_id: Optional[str] = None):
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    requested_context_id = context_id
    effective_context_id = requested_context_id or meta.context_id
    ros_env = _build_ros_env()
    stale_context_warning: Optional[str] = None
    if effective_context_id:
        ctx = context_store.get_context(effective_context_id)
        if not ctx:
            if requested_context_id:
                raise HTTPException(status_code=404, detail=f"Context not found: {effective_context_id}")
            stale_context_warning = (
                f"session context missing: {effective_context_id}. "
                "fallback to backend ROS environment."
            )
            session_store.set_context_id(session_id, None)
            effective_context_id = None
        else:
            ros_env = _build_ros_env(
                ros_domain_id=ctx.ros_domain_id,
                rmw_implementation=ctx.rmw_implementation,
            )
    try:
        payload = await asyncio.to_thread(_capture_runtime_entities, ros_env)
        if stale_context_warning:
            if payload.get("warning"):
                payload["warning"] = f"{payload['warning']} / {stale_context_warning}"
            else:
                payload["warning"] = stale_context_warning
        payload["context_id"] = effective_context_id
        return payload
    except Exception as exc:
        return {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "nodes": [],
            "topics": [],
            "node_count": 0,
            "topic_count": 0,
            "ros_domain_id": ros_env.get("ROS_DOMAIN_ID", str(settings.ros_domain_id)),
            "daemon_status": "unknown",
            "warning": None,
            "error": str(exc),
            "context_id": effective_context_id,
        }


@router.get("/stage-b/traces")
async def list_traces(session_id: str):
    stage_dir = session_store.get_stage_dir(session_id, "B")
    result = []
    if stage_dir.exists():
        for scenario_dir in sorted(stage_dir.iterdir()):
            if scenario_dir.is_dir():
                meta = _read_scenario_meta(scenario_dir)
                tracepoints = meta.get("tracepoints", []) if isinstance(meta.get("tracepoints", []), list) else []
                preset = _normalize_preset(str(meta.get("tracepoint_preset") or _infer_tracepoint_preset(tracepoints)))
                trace_dir = scenario_dir / "trace"
                size = sum(
                    f.stat().st_size
                    for f in trace_dir.rglob("*") if f.is_file()
                ) if trace_dir.exists() else 0
                result.append({
                    "scenario": scenario_dir.name,
                    "size_mb": round(size / 1_048_576, 2),
                    "trace_path": str(trace_dir),
                    "tracepoint_preset": preset,
                    "tracepoint_count": len(tracepoints),
                    "node_snapshot_at": meta.get("node_snapshot_at"),
                    "observed_nodes": meta.get("observed_nodes", []),
                    "observed_node_count": int(meta.get("observed_node_count", 0) or 0),
                })
    return result


def _summarize_callback(
    name: str,
    values: np.ndarray,
    *,
    node_name: str = "unknown",
    callback_type: str = "unknown",
) -> dict:
    vals = np.asarray(values, dtype=float)
    return {
        "callback_name": name,
        "node_name": node_name,
        "callback_type": callback_type,
        "sample_count": int(len(vals)),
        "mean_us": round(float(vals.mean()), 1),
        "p95_us": round(float(np.percentile(vals, 95)), 1),
        "p99_us": round(float(np.percentile(vals, 99)), 1),
        "max_us": round(float(vals.max()), 1),
    }


def _scenario_stats(trace_dir: Path) -> tuple[list[dict], int]:
    callback_profiles = load_trace_callback_profiles(trace_dir)
    rows: list[dict] = []
    total_samples = 0
    for profile in callback_profiles:
        cb_name = str(profile.get("callback_name", "unknown"))
        node_name = str(profile.get("node_name", "unknown"))
        callback_type = str(profile.get("callback_type", "unknown"))
        values = np.asarray(profile.get("durations_us", []), dtype=float)
        if len(values) == 0:
            continue
        row = _summarize_callback(
            cb_name,
            values,
            node_name=node_name,
            callback_type=callback_type,
        )
        rows.append(row)
        total_samples += row["sample_count"]
    rows.sort(key=lambda r: (r["p99_us"], r["max_us"], r["node_name"]), reverse=True)
    return rows, total_samples


def _trace_data_source() -> str:
    return "trace"


_TS_RE = re.compile(r"^\[(\d{1,2}):(\d{2}):(\d{2})\.(\d{1,9})\]")
_PROCNAME_RE = re.compile(r'procname = "([^"]+)"')
_TAKEN_RE = re.compile(r"\btaken = ([01])")
_TIMEOUT_RE = re.compile(r"\btimeout = (-?\d+)")


def _extract_ts_seconds(line: str) -> Optional[float]:
    m = _TS_RE.match(line)
    if not m:
        return None
    h = int(m.group(1))
    minute = int(m.group(2))
    sec = int(m.group(3))
    frac = m.group(4).ljust(9, "0")[:9]
    nsec = int(frac)
    return float(h * 3600 + minute * 60 + sec) + (nsec / 1_000_000_000.0)


def _extract_procname(line: str) -> Optional[str]:
    m = _PROCNAME_RE.search(line)
    if not m:
        return None
    raw = m.group(1).strip()
    return raw or None


def _safe_percentile_ms(values_sec: list[float], p: int) -> Optional[float]:
    if len(values_sec) < 2:
        return None
    diffs_ms = np.diff(np.asarray(values_sec, dtype=float)) * 1000.0
    diffs_ms = diffs_ms[diffs_ms >= 0]
    if len(diffs_ms) == 0:
        return None
    return round(float(np.percentile(diffs_ms, p)), 3)


def _compute_executor_dds_metrics(trace_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    exec_get_ready = 0
    exec_execute = 0
    exec_wait = 0
    exec_wait_timeout_neg = 0
    exec_proc_counter: Counter[str] = Counter()
    exec_ready_by_proc: Counter[str] = Counter()
    exec_execute_by_proc: Counter[str] = Counter()
    exec_wait_by_proc: Counter[str] = Counter()

    rmw_publish = 0
    rmw_take = 0
    rmw_take_success = 0
    rcl_publish = 0
    rcl_take = 0
    dds_pub_proc_counter: Counter[str] = Counter()
    dds_take_proc_counter: Counter[str] = Counter()
    dds_take_success_by_proc: Counter[str] = Counter()
    rmw_publish_ts: list[float] = []
    rmw_take_success_ts: list[float] = []

    cmd = ["babeltrace2", str(trace_dir)]
    try:
        with subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        ) as proc:
            if not proc.stdout:
                raise RuntimeError("empty babeltrace2 stdout")
            for line in proc.stdout:
                if "ros2:rclcpp_executor_get_next_ready" in line:
                    exec_get_ready += 1
                    procname = _extract_procname(line)
                    if procname:
                        exec_proc_counter[procname] += 1
                        exec_ready_by_proc[procname] += 1
                    continue
                if "ros2:rclcpp_executor_execute" in line:
                    exec_execute += 1
                    procname = _extract_procname(line)
                    if procname:
                        exec_proc_counter[procname] += 1
                        exec_execute_by_proc[procname] += 1
                    continue
                if "ros2:rclcpp_executor_wait_for_work" in line:
                    exec_wait += 1
                    procname = _extract_procname(line)
                    if procname:
                        exec_proc_counter[procname] += 1
                        exec_wait_by_proc[procname] += 1
                    timeout_match = _TIMEOUT_RE.search(line)
                    if timeout_match and int(timeout_match.group(1)) < 0:
                        exec_wait_timeout_neg += 1
                    continue

                if "ros2:rmw_publish" in line:
                    rmw_publish += 1
                    procname = _extract_procname(line)
                    if procname:
                        dds_pub_proc_counter[procname] += 1
                    ts_sec = _extract_ts_seconds(line)
                    if ts_sec is not None:
                        rmw_publish_ts.append(ts_sec)
                    continue
                if "ros2:rmw_take" in line:
                    rmw_take += 1
                    procname = _extract_procname(line)
                    if procname:
                        dds_take_proc_counter[procname] += 1
                    taken_match = _TAKEN_RE.search(line)
                    is_taken = bool(taken_match and taken_match.group(1) == "1")
                    if is_taken:
                        rmw_take_success += 1
                        if procname:
                            dds_take_success_by_proc[procname] += 1
                        ts_sec = _extract_ts_seconds(line)
                        if ts_sec is not None:
                            rmw_take_success_ts.append(ts_sec)
                    continue
                if "ros2:rcl_publish" in line:
                    rcl_publish += 1
                    continue
                if "ros2:rcl_take" in line:
                    rcl_take += 1
                    continue
    except FileNotFoundError:
        return (
            {
                "available": False,
                "error": "babeltrace2 not found",
            },
            {
                "available": False,
                "error": "babeltrace2 not found",
            },
        )
    except Exception as exc:
        msg = str(exc).strip() or "failed to analyze trace"
        return (
            {
                "available": False,
                "error": msg[:200],
            },
            {
                "available": False,
                "error": msg[:200],
            },
        )

    exec_events_total = exec_get_ready + exec_execute + exec_wait
    top_exec_proc = exec_proc_counter.most_common(1)
    execute_per_ready_pct = round((exec_execute / exec_get_ready) * 100.0, 1) if exec_get_ready > 0 else 0.0
    wait_timeout_neg_pct = round((exec_wait_timeout_neg / exec_wait) * 100.0, 1) if exec_wait > 0 else 0.0

    executor_metrics = {
        "available": True,
        "event_count": exec_events_total,
        "get_next_ready_count": exec_get_ready,
        "execute_count": exec_execute,
        "wait_for_work_count": exec_wait,
        "ready_without_execute_count": max(exec_get_ready - exec_execute, 0),
        "execute_per_ready_pct": execute_per_ready_pct,
        "wait_timeout_negative_pct": wait_timeout_neg_pct,
        "top_procname": top_exec_proc[0][0] if top_exec_proc else None,
        "top_procname_events": int(top_exec_proc[0][1]) if top_exec_proc else 0,
        "ready_by_proc": dict(exec_ready_by_proc),
        "execute_by_proc": dict(exec_execute_by_proc),
        "wait_by_proc": dict(exec_wait_by_proc),
        "event_by_proc": dict(exec_proc_counter),
    }

    dds_events_total = rmw_publish + rmw_take + rcl_publish + rcl_take
    take_success_pct = round((rmw_take_success / rmw_take) * 100.0, 1) if rmw_take > 0 else 0.0
    top_pub_proc = dds_pub_proc_counter.most_common(1)
    top_take_proc = dds_take_proc_counter.most_common(1)
    dds_metrics = {
        "available": True,
        "event_count": dds_events_total,
        "rmw_publish_count": rmw_publish,
        "rmw_take_count": rmw_take,
        "rmw_take_success_count": rmw_take_success,
        "rmw_take_success_pct": take_success_pct,
        "rcl_publish_count": rcl_publish,
        "rcl_take_count": rcl_take,
        "publish_interval_p50_ms": _safe_percentile_ms(rmw_publish_ts, 50),
        "publish_interval_p95_ms": _safe_percentile_ms(rmw_publish_ts, 95),
        "take_success_interval_p50_ms": _safe_percentile_ms(rmw_take_success_ts, 50),
        "take_success_interval_p95_ms": _safe_percentile_ms(rmw_take_success_ts, 95),
        "top_publisher_procname": top_pub_proc[0][0] if top_pub_proc else None,
        "top_publisher_count": int(top_pub_proc[0][1]) if top_pub_proc else 0,
        "top_taker_procname": top_take_proc[0][0] if top_take_proc else None,
        "top_taker_count": int(top_take_proc[0][1]) if top_take_proc else 0,
        "publish_by_proc": dict(dds_pub_proc_counter),
        "take_by_proc": dict(dds_take_proc_counter),
        "take_success_by_proc": dict(dds_take_success_by_proc),
    }
    return executor_metrics, dds_metrics


def _matches_result_view(preset: str, view: Optional[str]) -> bool:
    if not view:
        return True
    if view == "full":
        return preset == "full"
    if view == "callback_wcet":
        return preset in {"callback_wcet", "full"}
    if view == "executor_queue":
        return preset in {"executor_queue", "full"}
    if view == "dds_latency":
        return preset in {"dds_latency", "full"}
    return preset == view


def _collect_callback_stats(
    stage_dir: Path,
    *,
    scenario: Optional[str] = None,
    view: Optional[str] = None,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if not stage_dir.exists():
        return result

    for scenario_dir in sorted(stage_dir.iterdir()):
        if not scenario_dir.is_dir():
            continue
        if scenario and scenario_dir.name != scenario:
            continue
        meta = _read_scenario_meta(scenario_dir)
        tracepoints = meta.get("tracepoints", []) if isinstance(meta.get("tracepoints", []), list) else []
        preset = _normalize_preset(str(meta.get("tracepoint_preset") or _infer_tracepoint_preset(tracepoints)))
        if not _matches_result_view(preset, view):
            continue

        trace_dir = scenario_dir / "trace"
        if not trace_dir.exists():
            continue
        if preset in {"executor_queue", "dds_latency"}:
            # These presets do not target callback duration events.
            rows, total_samples = [], 0
        else:
            rows, total_samples = _scenario_stats(trace_dir)

        executor_metrics: Optional[dict[str, Any]] = None
        dds_metrics: Optional[dict[str, Any]] = None
        if preset in {"executor_queue", "dds_latency", "full"}:
            executor_metrics, dds_metrics = _compute_executor_dds_metrics(trace_dir)

        result.append({
            "scenario": scenario_dir.name,
            "callback_count": len(rows),
            "sample_count": total_samples,
            "data_source": _trace_data_source(),
            "tracepoint_preset": preset,
            "tracepoint_count": len(tracepoints),
            "callbacks": rows,
            "executor_metrics": executor_metrics,
            "dds_metrics": dds_metrics,
        })
    return result


def _load_json_dict(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _load_yaml_dict(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _normalize_lookup(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").strip().lower())


def _node_aliases(node: dict[str, Any]) -> set[str]:
    aliases: set[str] = set()
    node_id = str(node.get("id", "")).strip()
    executable = str(node.get("executable", "")).strip()
    for raw in (node_id, executable):
        if not raw:
            continue
        aliases.add(raw)
        aliases.add(raw.split("/")[-1])
        aliases.add(Path(raw).name)
        stem = Path(raw).stem
        if stem:
            aliases.add(stem)
    return {_normalize_lookup(alias) for alias in aliases if alias}


def _build_alias_to_node_ids(nodes: list[dict[str, Any]]) -> dict[str, list[str]]:
    alias_map: dict[str, list[str]] = {}
    for node in nodes:
        node_id = str(node.get("id", "")).strip()
        if not node_id:
            continue
        for alias in _node_aliases(node):
            alias_map.setdefault(alias, [])
            if node_id not in alias_map[alias]:
                alias_map[alias].append(node_id)
    return alias_map


def _resolve_node_ids(name: str, alias_map: dict[str, list[str]]) -> list[str]:
    key = _normalize_lookup(name)
    if not key:
        return []
    direct = alias_map.get(key)
    if direct:
        return list(direct)

    fuzzy_hits: list[str] = []
    if len(key) >= 4:
        for alias, node_ids in alias_map.items():
            if alias.startswith(key) or key.startswith(alias):
                for node_id in node_ids:
                    if node_id not in fuzzy_hits:
                        fuzzy_hits.append(node_id)
    return fuzzy_hits


def _resolve_primary_node_id(name: str, alias_map: dict[str, list[str]]) -> Optional[str]:
    ids = _resolve_node_ids(name, alias_map)
    return ids[0] if ids else None


def _status_rank(status: str) -> int:
    if status == "VIOLATED":
        return 3
    if status == "MARGINAL":
        return 2
    if status == "SAFE":
        return 1
    return 0


def _merge_status(statuses: list[str]) -> str:
    if not statuses:
        return "UNKNOWN"
    return max(statuses, key=_status_rank)


def _scenario_base_name(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    return raw.split("__", 1)[0].strip()


def _resolve_runtime_graph_path(scenario_dir: Path, scenario_meta: dict[str, Any]) -> Optional[Path]:
    candidates: list[Path] = []
    raw_path = scenario_meta.get("runtime_graph_path")
    if isinstance(raw_path, str) and raw_path.strip():
        p = Path(raw_path.strip()).expanduser()
        candidates.append(p)
        if not p.is_absolute():
            candidates.append((scenario_dir / p).resolve())
    candidates.append(scenario_dir / "runtime_graph.json")
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        if candidate.exists():
            return candidate
    return None


def _build_execution_graph_payload(session_id: str, scenario: Optional[str] = None) -> dict[str, Any]:
    stage_a_dir = session_store.get_stage_dir(session_id, "A")
    stage_b_dir = session_store.get_stage_dir(session_id, "B")
    stage_c_dir = session_store.get_stage_dir(session_id, "C")

    scenario_dirs = sorted(
        [p for p in stage_b_dir.iterdir() if p.is_dir()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    ) if stage_b_dir.exists() else []
    available_scenarios = [p.name for p in scenario_dirs]
    scenario_alias_to_name: dict[str, str] = {}
    for name in available_scenarios:
        if name not in scenario_alias_to_name:
            scenario_alias_to_name[name] = name
        base = _scenario_base_name(name)
        if base and base not in scenario_alias_to_name:
            scenario_alias_to_name[base] = name

    if scenario:
        selected_scenario = scenario_alias_to_name.get(scenario)
        if not selected_scenario:
            raise ValueError(f"Unknown scenario: {scenario}")
    else:
        selected_scenario = available_scenarios[0] if available_scenarios else None

    selected_stats: Optional[dict[str, Any]] = None
    if selected_scenario:
        stats_rows = _collect_callback_stats(stage_b_dir, scenario=selected_scenario)
        if stats_rows:
            selected_stats = stats_rows[0]

    diagnostics: list[str] = []
    inventory_graph_path = stage_a_dir / "graph.json"
    inventory_graph = _load_json_dict(inventory_graph_path)
    inventory_nodes = [
        node for node in inventory_graph.get("nodes", [])
        if isinstance(node, dict)
    ]
    inventory_topics = [
        topic for topic in inventory_graph.get("topics", [])
        if isinstance(topic, dict)
    ]

    graph_source = "stage_a_inventory"
    graph_snapshot_at = inventory_graph.get("captured_at")
    graph_nodes = inventory_nodes
    graph_topics = inventory_topics

    selected_scenario_meta: dict[str, Any] = {}
    runtime_graph_path: Optional[Path] = None
    if selected_scenario:
        scenario_dir = stage_b_dir / selected_scenario
        selected_scenario_meta = _read_scenario_meta(scenario_dir)
        runtime_graph_path = _resolve_runtime_graph_path(scenario_dir, selected_scenario_meta)
        if runtime_graph_path:
            runtime_graph = _load_json_dict(runtime_graph_path)
            runtime_nodes = [
                node for node in runtime_graph.get("nodes", [])
                if isinstance(node, dict)
            ]
            runtime_topics = [
                topic for topic in runtime_graph.get("topics", [])
                if isinstance(topic, dict)
            ]
            if runtime_nodes or runtime_topics:
                graph_nodes = runtime_nodes
                graph_topics = runtime_topics
                graph_source = str(runtime_graph.get("source") or "runtime_snapshot")
                graph_snapshot_at = (
                    runtime_graph.get("captured_at")
                    or selected_scenario_meta.get("runtime_graph_snapshot_at")
                )
                runtime_warnings = runtime_graph.get("meta", {}).get("warnings", [])
                if isinstance(runtime_warnings, list):
                    for warning in runtime_warnings:
                        if isinstance(warning, str) and warning.strip():
                            diagnostics.append(f"runtime graph: {warning.strip()}")
            else:
                diagnostics.append(
                    "선택 시나리오 runtime_graph.json이 비어 있어 Stage A inventory graph로 대체했습니다."
                )
        else:
            diagnostics.append(
                "선택 시나리오 runtime_graph.json이 없어 Stage A inventory graph를 사용했습니다."
            )

    if not graph_nodes and not graph_topics:
        raise FileNotFoundError("그래프 데이터가 없습니다. Stage A 또는 Stage B를 먼저 실행하세요.")

    callbacks = selected_stats.get("callbacks", []) if selected_stats else []
    executor_metrics_raw = selected_stats.get("executor_metrics") if selected_stats else None
    dds_metrics_raw = selected_stats.get("dds_metrics") if selected_stats else None
    executor_metrics = executor_metrics_raw if isinstance(executor_metrics_raw, dict) else {}
    dds_metrics = dds_metrics_raw if isinstance(dds_metrics_raw, dict) else {}

    alias_map = _build_alias_to_node_ids(graph_nodes)
    callback_by_node: dict[str, dict[str, Any]] = {}
    unresolved_callback_nodes: set[str] = set()
    for row in callbacks:
        node_name = str(row.get("node_name", "unknown")).strip()
        if not node_name or node_name == "unknown":
            continue
        node_id = _resolve_primary_node_id(node_name, alias_map)
        if not node_id:
            unresolved_callback_nodes.add(node_name)
            continue
        agg = callback_by_node.setdefault(node_id, {
            "callback_count": 0,
            "sample_count": 0,
            "p99_us_max": 0.0,
            "max_us_max": 0.0,
            "mean_us_weighted_sum": 0.0,
        })
        sample_count = int(row.get("sample_count", 0) or 0)
        mean_us = float(row.get("mean_us", 0.0) or 0.0)
        agg["callback_count"] += 1
        agg["sample_count"] += sample_count
        agg["p99_us_max"] = max(agg["p99_us_max"], float(row.get("p99_us", 0.0) or 0.0))
        agg["max_us_max"] = max(agg["max_us_max"], float(row.get("max_us", 0.0) or 0.0))
        agg["mean_us_weighted_sum"] += mean_us * sample_count

    for node_id, agg in callback_by_node.items():
        sample_count = int(agg.get("sample_count", 0) or 0)
        agg["mean_us_weighted"] = round(
            float(agg["mean_us_weighted_sum"]) / sample_count,
            3,
        ) if sample_count > 0 else 0.0
        agg.pop("mean_us_weighted_sum", None)

    def _map_proc_counter(counter: dict[str, Any]) -> dict[str, int]:
        result: dict[str, int] = {}
        for procname, raw_count in (counter or {}).items():
            try:
                count = int(raw_count)
            except (TypeError, ValueError):
                continue
            if count <= 0:
                continue
            node_id = _resolve_primary_node_id(str(procname), alias_map)
            if not node_id:
                continue
            result[node_id] = result.get(node_id, 0) + count
        return result

    exec_ready_by_node = _map_proc_counter(executor_metrics.get("ready_by_proc", {}))
    exec_execute_by_node = _map_proc_counter(executor_metrics.get("execute_by_proc", {}))
    exec_wait_by_node = _map_proc_counter(executor_metrics.get("wait_by_proc", {}))
    dds_publish_by_node = _map_proc_counter(dds_metrics.get("publish_by_proc", {}))
    dds_take_by_node = _map_proc_counter(dds_metrics.get("take_by_proc", {}))
    dds_take_success_by_node = _map_proc_counter(dds_metrics.get("take_success_by_proc", {}))

    chains_data = _load_yaml_dict(stage_a_dir / "chains.yaml")
    chain_defs = chains_data.get("chains", [])
    chain_defs = chain_defs if isinstance(chain_defs, list) else []
    tasks_path = stage_c_dir / "tasks.yaml"
    tasks_data = _load_yaml_dict(tasks_path)
    e2e_rows = tasks_data.get("chains_e2e", [])
    e2e_rows = e2e_rows if isinstance(e2e_rows, list) else []
    e2e_by_chain: dict[str, dict[str, Any]] = {}
    for row in e2e_rows:
        if not isinstance(row, dict):
            continue
        cid = str(row.get("chain_id", "")).strip()
        if cid:
            e2e_by_chain[cid] = row

    node_chain_map: dict[str, set[str]] = {}
    node_chain_status_map: dict[str, list[str]] = {}
    chains_payload: list[dict[str, Any]] = []
    for chain in chain_defs:
        if not isinstance(chain, dict):
            continue
        chain_id = str(chain.get("id", "")).strip() or "unknown"
        chain_nodes = chain.get("nodes", [])
        chain_nodes = chain_nodes if isinstance(chain_nodes, list) else []
        resolved_node_ids: set[str] = set()
        for raw_name in chain_nodes:
            if not isinstance(raw_name, str):
                continue
            for node_id in _resolve_node_ids(raw_name, alias_map):
                resolved_node_ids.add(node_id)
        e2e = e2e_by_chain.get(chain_id, {})
        chain_status = str(e2e.get("status", "UNKNOWN")) if isinstance(e2e, dict) else "UNKNOWN"
        for node_id in resolved_node_ids:
            node_chain_map.setdefault(node_id, set()).add(chain_id)
            node_chain_status_map.setdefault(node_id, []).append(chain_status)
        chains_payload.append({
            "chain_id": chain_id,
            "name": chain.get("name", chain_id),
            "deadline_ms": chain.get("deadline_ms"),
            "status": chain_status,
            "e2e_wc_ms": e2e.get("E2E_wc_ms") if isinstance(e2e, dict) else None,
            "margin_remaining_ms": e2e.get("margin_remaining_ms") if isinstance(e2e, dict) else None,
            "node_ids": sorted(resolved_node_ids),
            "raw_nodes": [str(n) for n in chain_nodes if isinstance(n, str)],
        })

    if selected_stats:
        selected_preset = str(selected_stats.get("tracepoint_preset", "unknown"))
        if selected_preset == "callback_wcet":
            diagnostics.append(
                "preset=callback_wcet: callback WCET 중심 추적이라 executor/dds 메트릭은 비어 있는 것이 정상입니다."
            )
        elif selected_preset == "executor_queue":
            diagnostics.append(
                "preset=executor_queue: executor 이벤트 중심 추적이라 callback duration 요약은 비어 있을 수 있습니다."
            )
        elif selected_preset == "dds_latency":
            diagnostics.append(
                "preset=dds_latency: DDS 이벤트 중심 추적이라 callback duration 요약은 비어 있을 수 있습니다."
            )

    if chain_defs and (not tasks_path.exists() or not e2e_rows):
        diagnostics.append(
            "Stage C tasks.yaml(E2E 결과)이 없어 chain status가 UNKNOWN으로 보일 수 있습니다."
        )
    elif chain_defs and all(
        str(chain.get("status", "UNKNOWN")) == "UNKNOWN"
        for chain in chains_payload
    ):
        diagnostics.append(
            "Stage C 결과의 chain status가 모두 UNKNOWN입니다. 상한 추정 결과를 확인하세요."
        )

    if unresolved_callback_nodes:
        diagnostics.append(
            f"콜백-노드 매핑 실패: {len(unresolved_callback_nodes)}개 노드를 실행 그래프에서 찾지 못했습니다."
        )

    nodes_payload: list[dict[str, Any]] = []
    for node in graph_nodes:
        node_id = str(node.get("id", "")).strip()
        if not node_id:
            continue
        callback = callback_by_node.get(node_id)
        ready_count = exec_ready_by_node.get(node_id, 0)
        execute_count = exec_execute_by_node.get(node_id, 0)
        wait_count = exec_wait_by_node.get(node_id, 0)
        publish_count = dds_publish_by_node.get(node_id, 0)
        take_count = dds_take_by_node.get(node_id, 0)
        take_success_count = dds_take_success_by_node.get(node_id, 0)
        chain_ids = sorted(node_chain_map.get(node_id, set()))
        chain_status = _merge_status(node_chain_status_map.get(node_id, []))

        nodes_payload.append({
            "id": node_id,
            "label": node.get("executable") or node_id.split("/")[-1] or node_id,
            "package": node.get("package"),
            "executable": node.get("executable"),
            "namespace": node.get("namespace"),
            "chain_ids": chain_ids,
            "chain_status": chain_status,
            "callback": callback,
            "executor": {
                "ready_count": ready_count,
                "execute_count": execute_count,
                "wait_count": wait_count,
                "execute_per_ready_pct": round((execute_count / ready_count) * 100.0, 1) if ready_count > 0 else 0.0,
            } if (ready_count or execute_count or wait_count) else None,
            "dds": {
                "publish_count": publish_count,
                "take_count": take_count,
                "take_success_count": take_success_count,
                "take_success_pct": round((take_success_count / take_count) * 100.0, 1) if take_count > 0 else 0.0,
            } if (publish_count or take_count or take_success_count) else None,
        })

    topics_payload: list[dict[str, Any]] = []
    node_chain_status_lookup = {n["id"]: n.get("chain_status", "UNKNOWN") for n in nodes_payload}
    for topic in graph_topics:
        name = str(topic.get("name", "")).strip()
        publishers = [
            str(v) for v in topic.get("publishers", [])
            if isinstance(v, str)
        ] if isinstance(topic.get("publishers", []), list) else []
        subscribers = [
            str(v) for v in topic.get("subscribers", [])
            if isinstance(v, str)
        ] if isinstance(topic.get("subscribers", []), list) else []
        pub_statuses = [node_chain_status_lookup.get(n, "UNKNOWN") for n in publishers if n in node_chain_status_lookup]
        sub_statuses = [node_chain_status_lookup.get(n, "UNKNOWN") for n in subscribers if n in node_chain_status_lookup]
        topics_payload.append({
            "id": f"topic:{name}",
            "name": name,
            "type": topic.get("type", ""),
            "publishers": publishers,
            "subscribers": subscribers,
            "publisher_chain_status": _merge_status(pub_statuses),
            "subscriber_chain_status": _merge_status(sub_statuses),
        })

    scenario_metrics = None
    if selected_stats:
        scenario_metrics = {
            "scenario": selected_stats.get("scenario"),
            "tracepoint_preset": selected_stats.get("tracepoint_preset"),
            "callback_count": selected_stats.get("callback_count"),
            "sample_count": selected_stats.get("sample_count"),
            "executor_metrics": selected_stats.get("executor_metrics"),
            "dds_metrics": selected_stats.get("dds_metrics"),
        }

    return {
        "session_id": session_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "selected_scenario": selected_scenario,
        "available_scenarios": available_scenarios,
        "graph_source": graph_source,
        "graph_snapshot_at": graph_snapshot_at,
        "nodes": nodes_payload,
        "topics": topics_payload,
        "chains": chains_payload,
        "scenario_metrics": scenario_metrics,
        "diagnostics": list(dict.fromkeys(diagnostics)),
        "unresolved_callback_nodes": sorted(unresolved_callback_nodes),
    }


@router.get("/stage-b/callback-stats")
async def callback_stats(session_id: str):
    stage_dir = session_store.get_stage_dir(session_id, "B")
    return await asyncio.to_thread(_collect_callback_stats, stage_dir)


@router.get("/stage-b/execution-graph")
async def execution_graph(session_id: str, scenario: Optional[str] = None):
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    try:
        payload = await asyncio.to_thread(_build_execution_graph_payload, session_id, scenario)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    stage_dir = session_store.get_stage_dir(session_id, "B")
    stage_dir.mkdir(parents=True, exist_ok=True)
    (stage_dir / "execution_graph.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return payload


@router.get("/stage-b/callback-stats/export")
async def export_callback_stats(
    session_id: str,
    format: str = "csv",
    scenario: Optional[str] = None,
    view: Optional[str] = None,
):
    if format not in {"csv", "json"}:
        raise HTTPException(status_code=400, detail="format must be one of: csv, json")

    stage_dir = session_store.get_stage_dir(session_id, "B")
    stats = await asyncio.to_thread(
        _collect_callback_stats,
        stage_dir,
        scenario=scenario,
        view=view,
    )

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    scenario_suffix = f"_{scenario}" if scenario else ""
    view_suffix = f"_{view}" if view else ""

    if format == "json":
        payload = {
            "session_id": session_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "scenario": scenario,
            "view": view,
            "items": stats,
        }
        data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        filename = f"callback_summary_{session_id[:8]}{scenario_suffix}{view_suffix}_{ts}.json"
        return StreamingResponse(
            io.BytesIO(data),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "scenario",
        "tracepoint_preset",
        "tracepoint_count",
        "callback_count",
        "sample_count",
        "callback_name",
        "node_name",
        "callback_type",
        "callback_sample_count",
        "mean_us",
        "p95_us",
        "p99_us",
        "max_us",
    ])
    for item in stats:
        callbacks = item.get("callbacks", [])
        if callbacks:
            for row in callbacks:
                writer.writerow([
                    item.get("scenario", ""),
                    item.get("tracepoint_preset", ""),
                    item.get("tracepoint_count", 0),
                    item.get("callback_count", 0),
                    item.get("sample_count", 0),
                    row.get("callback_name", ""),
                    row.get("node_name", ""),
                    row.get("callback_type", ""),
                    row.get("sample_count", 0),
                    row.get("mean_us", 0),
                    row.get("p95_us", 0),
                    row.get("p99_us", 0),
                    row.get("max_us", 0),
                ])
            continue
        writer.writerow([
            item.get("scenario", ""),
            item.get("tracepoint_preset", ""),
            item.get("tracepoint_count", 0),
            item.get("callback_count", 0),
            item.get("sample_count", 0),
            "",
            "",
            "",
            0,
            0,
            0,
            0,
            0,
        ])

    data = buf.getvalue().encode("utf-8")
    filename = f"callback_summary_{session_id[:8]}{scenario_suffix}{view_suffix}_{ts}.csv"
    return StreamingResponse(
        io.BytesIO(data),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/stage-b/trace-download/{scenario_name}")
async def download_trace(session_id: str, scenario_name: str):
    """Download a scenario's LTTng CTF trace directory as a ZIP archive (FR-B-006)."""
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")

    stage_dir = session_store.get_stage_dir(session_id, "B")
    scenario_dir = stage_dir / scenario_name
    trace_dir = scenario_dir / "trace"
    if not trace_dir.exists():
        raise HTTPException(status_code=404, detail=f"Trace not found for scenario '{scenario_name}'")

    def _build_zip() -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(trace_dir.rglob("*")):
                if f.is_file():
                    arcname = f.relative_to(trace_dir.parent)
                    zf.write(f, arcname)
        return buf.getvalue()

    zip_bytes = await asyncio.to_thread(_build_zip)
    filename = f"trace_{session_id[:8]}_{scenario_name}.zip"
    return StreamingResponse(
        io.BytesIO(zip_bytes),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
