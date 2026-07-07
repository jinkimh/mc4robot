"""Stage B — LTTng tracing session orchestration."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.artifacts.store import session_store
from app.config import settings
from app.models.stage_b import ScenarioConfig, ScenarioMeta, TRACEPOINT_SETS

log = logging.getLogger(__name__)


def _base_ros_env(
    *,
    ros_domain_id: Optional[int] = None,
    rmw_implementation: Optional[str] = None,
) -> dict[str, str]:
    env = os.environ.copy()
    env["ROS_DOMAIN_ID"] = str(settings.ros_domain_id if ros_domain_id is None else ros_domain_id)
    if rmw_implementation:
        env["RMW_IMPLEMENTATION"] = rmw_implementation
    return env


# ─── Tracepoint list builder ─────────────────────────────────────────────────

def build_tracepoint_list(config: ScenarioConfig) -> list[str]:
    if config.custom_tracepoints:
        return config.custom_tracepoints
    return TRACEPOINT_SETS.get(config.tracepoint_preset, [])


# ─── Load generator ──────────────────────────────────────────────────────────

def _resolve_topic_msg_type(topic: str, ros_env: dict) -> str:
    """Query the message type for a topic via `ros2 topic type`. Returns empty on failure."""
    try:
        result = subprocess.run(
            ["ros2", "topic", "type", topic],
            capture_output=True, text=True, timeout=5, env=ros_env,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        pass
    return ""


def start_load_generators(scenario: ScenarioConfig, ros_env: dict[str, str]) -> list[subprocess.Popen]:
    procs: list[subprocess.Popen] = []

    # CPU stress
    if scenario.load.stress_cpu_percent > 0:
        try:
            p = subprocess.Popen(
                ["stress-ng", "--cpu", "0",
                 f"--cpu-load={scenario.load.stress_cpu_percent}", "--timeout", "300s"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=ros_env,
            )
            procs.append(p)
            log.info("stress-ng started (cpu-load=%d%%)", scenario.load.stress_cpu_percent)
        except FileNotFoundError:
            log.warning("stress-ng not found — skipping CPU stress")

    # Bag file replay (takes priority over extra_publishers for real data)
    if scenario.load.bag_path:
        bag_path = scenario.load.bag_path
        try:
            p = subprocess.Popen(
                ["ros2", "bag", "play", bag_path, "--loop"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=ros_env,
            )
            procs.append(p)
            log.info("ros2 bag play started: %s", bag_path)
        except FileNotFoundError:
            log.warning("ros2 not found — cannot start bag play for %s", bag_path)

    # Extra publishers (type-aware)
    for pub_cfg in scenario.load.extra_publishers:
        topic = pub_cfg.get("topic", "/dummy")
        rate = pub_cfg.get("rate_hz", 10)
        # Use explicitly provided msg_type, or query from the live topic, or fall back
        msg_type = pub_cfg.get("msg_type", "")
        if not msg_type:
            msg_type = _resolve_topic_msg_type(topic, ros_env)
        if not msg_type:
            msg_type = "std_msgs/msg/String"
            log.info("No msg_type for %s — defaulting to std_msgs/msg/String", topic)
        # Empty dict '{}' works for most message types (fields get default values)
        pub_data = pub_cfg.get("data", "{}")
        try:
            p = subprocess.Popen(
                ["ros2", "topic", "pub", "--rate", str(rate),
                 topic, msg_type, pub_data],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=ros_env,
            )
            procs.append(p)
            log.info("dummy publisher started: %s @ %sHz [%s]", topic, rate, msg_type)
        except FileNotFoundError:
            log.warning("ros2 not found — skipping dummy publisher for %s", topic)

    return procs


def stop_load_generators(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        try:
            p.terminate()
            p.wait(timeout=5)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass


# ─── LTTng trace session ─────────────────────────────────────────────────────


def _run_lttng_cmd(args: list[str], ros_env: Optional[dict[str, str]] = None) -> None:
    env = ros_env or _base_ros_env()
    result = subprocess.run(args, capture_output=True, text=True, env=env)
    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        stdout = (result.stdout or "").strip()
        detail = stderr if stderr else stdout
        raise RuntimeError(f"{' '.join(args)} failed: {detail[:500]}")


def _run_cmd_capture(
    args: list[str],
    timeout_sec: int = 20,
    ros_env: Optional[dict[str, str]] = None,
) -> tuple[int, str, str]:
    env = ros_env or _base_ros_env()
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            env=env,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"command not found: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"command timeout ({timeout_sec}s): {' '.join(args)}") from exc
    return result.returncode, (result.stdout or "").strip(), (result.stderr or "").strip()


def _capture_runtime_nodes(
    timeout_sec: int = 15,
    ros_env: Optional[dict[str, str]] = None,
) -> list[str]:
    """Capture runtime ROS nodes visible to this backend process."""
    rc, out, err = _run_cmd_capture(["ros2", "node", "list"], timeout_sec=timeout_sec, ros_env=ros_env)
    if rc != 0:
        detail = err or out or "unknown error"
        raise RuntimeError(f"`ros2 node list` failed: {detail[:200]}")
    nodes = sorted({line.strip() for line in out.splitlines() if line.strip()})
    return nodes


def _parse_node_fullname(name: str) -> tuple[str, str, str]:
    raw = (name or "").strip()
    if not raw:
        return "unknown", "", "/"
    if raw == "/":
        return "/", "/", "/"
    parts = [p for p in raw.split("/") if p]
    if not parts:
        return raw, "", "/"
    executable = parts[-1]
    namespace = "/" + "/".join(parts[:-1]) if len(parts) > 1 else "/"
    return raw, executable, namespace


def _capture_runtime_topics(
    timeout_sec: int = 20,
    ros_env: Optional[dict[str, str]] = None,
) -> list[str]:
    rc, out, err = _run_cmd_capture(
        ["ros2", "topic", "list", "--include-hidden-topics"],
        timeout_sec=timeout_sec,
        ros_env=ros_env,
    )
    if rc != 0:
        detail = err or out or "unknown error"
        raise RuntimeError(f"`ros2 topic list` failed: {detail[:200]}")
    topics = sorted({line.strip() for line in out.splitlines() if line.strip()})
    return topics


def _capture_topic_info(
    topic: str,
    *,
    timeout_sec: int = 10,
    ros_env: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    rc, out, err = _run_cmd_capture(
        ["ros2", "topic", "info", topic, "-v"],
        timeout_sec=timeout_sec,
        ros_env=ros_env,
    )
    if rc != 0:
        # Non-fatal: keep topic with empty endpoints/type.
        return {
            "name": topic,
            "type": "",
            "publishers": [],
            "subscribers": [],
            "qos": {},
            "info_error": (err or out or "unknown error")[:200],
        }

    msg_type = ""
    pubs: list[str] = []
    subs: list[str] = []
    mode: Optional[str] = None

    for raw_line in out.splitlines():
        line = raw_line.strip()
        lower = line.lower()
        if lower.startswith("type:") and not msg_type:
            msg_type = line.split(":", 1)[1].strip()
            continue
        if lower.startswith("publisher count"):
            mode = "pub"
            continue
        if lower.startswith("subscription count"):
            mode = "sub"
            continue
        if lower.startswith("node name:"):
            node_name = line.split(":", 1)[1].strip()
            if not node_name:
                continue
            if mode == "pub":
                pubs.append(node_name)
            elif mode == "sub":
                subs.append(node_name)

    return {
        "name": topic,
        "type": msg_type,
        "publishers": sorted(set(pubs)),
        "subscribers": sorted(set(subs)),
        "qos": {},
    }


def _capture_runtime_graph(
    *,
    ros_env: Optional[dict[str, str]] = None,
    max_topics: int = 200,
) -> dict[str, Any]:
    ros_domain_id = (ros_env or {}).get("ROS_DOMAIN_ID", str(settings.ros_domain_id))
    nodes_raw = _capture_runtime_nodes(ros_env=ros_env)
    topics_raw = _capture_runtime_topics(ros_env=ros_env)

    topics_selected = topics_raw[:max_topics] if max_topics > 0 else topics_raw
    topics: list[dict[str, Any]] = []
    referenced_nodes: set[str] = set(nodes_raw)
    topic_info_errors: list[str] = []
    for topic in topics_selected:
        info = _capture_topic_info(topic, ros_env=ros_env)
        topics.append(info)
        for pub in info.get("publishers", []):
            if isinstance(pub, str) and pub.strip():
                referenced_nodes.add(pub.strip())
        for sub in info.get("subscribers", []):
            if isinstance(sub, str) and sub.strip():
                referenced_nodes.add(sub.strip())
        if "info_error" in info:
            topic_info_errors.append(f"{topic}: {info['info_error']}")

    nodes: list[dict[str, Any]] = []
    for full_name in sorted(referenced_nodes):
        node_id, executable, namespace = _parse_node_fullname(full_name)
        nodes.append({
            "id": node_id,
            "package": "",
            "executable": executable or node_id,
            "namespace": namespace,
            "publishers": [],
            "subscribers": [],
            "services": [],
            "callback_groups": [],
            "executor": "unknown",
        })

    warnings: list[str] = []
    if len(topics_raw) > len(topics_selected):
        warnings.append(
            f"runtime topic snapshot truncated: {len(topics_selected)}/{len(topics_raw)} topics"
        )
    if topic_info_errors:
        warnings.append(f"topic info parse issues: {len(topic_info_errors)}")

    return {
        "source": "runtime_snapshot",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "ros_domain_id": ros_domain_id,
        "nodes": nodes,
        "topics": topics,
        "services": [],
        "meta": {
            "node_count": len(nodes),
            "topic_count": len(topics),
            "topic_info_errors": topic_info_errors[:30],
            "warnings": warnings,
        },
    }


def _verify_tracing_preflight(
    *,
    ros_env: Optional[dict[str, str]] = None,
    tracing_overlay_setup: Optional[str] = None,
    setup_scripts: Optional[list[str]] = None,
) -> dict[str, str]:
    """Ensure tracing-enabled ROS overlay and visible ROS UST events before Stage B."""
    overlay = Path(tracing_overlay_setup or settings.tracing_overlay_setup)
    source_scripts = list(setup_scripts or [])
    if overlay.exists():
        source_scripts.append(str(overlay))

    # Source the tracing overlay inside the check so the backend process itself
    # does NOT need to be started with the overlay in its environment.
    if source_scripts:
        missing = [s for s in source_scripts if not Path(s).exists()]
        if missing:
            raise RuntimeError(f"setup script not found: {missing[0]}")
        source_cmd = " && ".join([f"source '{s}'" for s in source_scripts])
        cmd = ["bash", "-c", f"{source_cmd} && ros2 run tracetools status"]
    else:
        cmd = ["ros2", "run", "tracetools", "status"]

    status_rc, status_out, status_err = _run_cmd_capture(cmd, timeout_sec=20, ros_env=ros_env)
    status_text = "\n".join(x for x in [status_out, status_err] if x).strip()

    if status_rc != 0 or "tracing enabled" not in status_text.lower():
        if overlay.exists():
            hint = (
                f"오버레이({overlay})를 source했으나 Tracing disabled입니다. "
                "오버레이가 LTTng UST 지원으로 빌드됐는지 확인하세요."
            )
        else:
            hint = (
                f"tracing overlay를 찾을 수 없습니다: {overlay}\n"
                "mc4ros2 설치 문서에 따라 overlay를 빌드하세요."
            )
        if status_text:
            hint = f"{hint}\n(현재 상태: {status_text.splitlines()[0]})"
        raise RuntimeError(hint)

    # ── LTTng session daemon check ─────────────────────────────────────────
    lttng_rc, lttng_out, lttng_err = _run_cmd_capture(["lttng", "list", "-u"], ros_env=ros_env)
    lttng_text = "\n".join(x for x in [lttng_out, lttng_err] if x).strip()

    # If sessiond is not available, auto-start a user-level instance and retry.
    lower_text = lttng_text.lower()
    daemon_unavailable = lttng_rc != 0 and (
        "session daemon" in lower_text
        or "sessiond" in lower_text
    )
    if daemon_unavailable:
        log.info("lttng-sessiond not reachable — starting user-level daemon...")
        start_err_detail = ""
        for attempt in range(1, 4):
            try:
                start = subprocess.run(
                    ["lttng-sessiond", "--background"],
                    capture_output=True,
                    text=True,
                )
                if start.returncode != 0:
                    start_err_detail = (
                        (start.stderr or start.stdout or "unknown error").strip()[:300]
                    )
            except FileNotFoundError as exc:
                raise RuntimeError("lttng-sessiond not found in PATH") from exc

            import time as _time
            _time.sleep(min(1 + attempt, 3))
            lttng_rc, lttng_out, lttng_err = _run_cmd_capture(["lttng", "list", "-u"], ros_env=ros_env)
            lttng_text = "\n".join(x for x in [lttng_out, lttng_err] if x).strip()
            if lttng_rc == 0:
                break
        if lttng_rc != 0 and start_err_detail:
            lttng_text = f"{lttng_text}\n(sessiond start: {start_err_detail})".strip()

    if lttng_rc != 0:
        raise RuntimeError(
            f"`lttng list -u` failed: {lttng_text[:300]}\n"
            "힌트: `lttng-sessiond --background` 를 먼저 실행하거나\n"
            "`sudo usermod -aG tracing $USER` 후 재로그인하세요."
        )

    # Warn if no ros2: events visible, but don't hard-fail (nodes may start after warmup).
    ros2_events_visible = "ros2:" in lttng_text
    if not ros2_events_visible:
        log.warning("lttng list -u: ros2: 이벤트 없음 — 대상 노드가 아직 실행되지 않았습니다")

    return {
        "tracetools_status": status_text.splitlines()[0] if status_text else "Tracing enabled",
        "ros2_event_probe": "ok" if ros2_events_visible else "no_live_nodes",
    }


def verify_tracing_preflight(
    *,
    ros_env: Optional[dict[str, str]] = None,
    tracing_overlay_setup: Optional[str] = None,
    setup_scripts: Optional[list[str]] = None,
) -> dict[str, str]:
    """Public wrapper for context/GUI preflight endpoint."""
    return _verify_tracing_preflight(
        ros_env=ros_env,
        tracing_overlay_setup=tracing_overlay_setup,
        setup_scripts=setup_scripts,
    )


def _start_lttng_session(
    session_name: str,
    trace_dir: Path,
    tracepoints: list[str],
    ros_env: Optional[dict[str, str]] = None,
) -> None:
    """Start an LTTng session with CLI commands (non-interactive)."""
    if subprocess.run(["which", "lttng"], capture_output=True).returncode != 0:
        raise RuntimeError("lttng CLI not found in PATH")

    trace_dir.mkdir(parents=True, exist_ok=True)

    # Best-effort cleanup from previous interrupted runs.
    subprocess.run(["lttng", "destroy", session_name], capture_output=True, text=True)

    try:
        _run_lttng_cmd(["lttng", "create", session_name, f"--output={trace_dir}"], ros_env=ros_env)
    except RuntimeError as exc:
        # sessiond may have died after preflight — restart it once and retry
        if "session daemon" in str(exc).lower():
            log.warning("lttng create: sessiond unavailable, restarting...")
            subprocess.Popen(
                ["lttng-sessiond", "--background"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            time.sleep(3)
            _run_lttng_cmd(["lttng", "create", session_name, f"--output={trace_dir}"], ros_env=ros_env)
        else:
            raise

    to_enable = tracepoints if tracepoints else ["ros2:*"]
    for event_name in to_enable:
        _run_lttng_cmd(["lttng", "enable-event", "--userspace", event_name, "-s", session_name], ros_env=ros_env)
    _run_lttng_cmd(["lttng", "add-context", "--userspace", "--type", "vpid",
                    "--type", "vtid", "--type", "procname", "-s", session_name], ros_env=ros_env)
    _run_lttng_cmd(["lttng", "start", session_name], ros_env=ros_env)


def _stop_lttng_session(session_name: str, ros_env: Optional[dict[str, str]] = None) -> None:
    try:
        _run_lttng_cmd(["lttng", "stop", session_name], ros_env=ros_env)
        _run_lttng_cmd(["lttng", "destroy", session_name], ros_env=ros_env)
    except Exception as exc:
        raise RuntimeError(f"LTTng fini failed: {exc}") from exc


# ─── Scenario runner ─────────────────────────────────────────────────────────

async def run_scenario(
    session_id: str,
    scenario: ScenarioConfig,
    queue: asyncio.Queue,
    ros_env: dict[str, str],
) -> None:
    stage_dir = session_store.get_stage_dir(session_id, "B")
    scenario_dir = stage_dir / scenario.name
    trace_dir = scenario_dir / "trace"
    scenario_dir.mkdir(parents=True, exist_ok=True)
    # Ensure a clean trace directory for each run so previous preset data
    # does not leak into current analysis.
    if trace_dir.exists():
        shutil.rmtree(trace_dir, ignore_errors=True)

    session_name = f"mc4ros2_{session_id[:8]}_{scenario.name}"
    tracepoints = build_tracepoint_list(scenario)

    async def emit(msg: str, level: str = "info") -> None:
        await queue.put({"type": "log", "level": level, "msg": f"[{scenario.name}] {msg}", "ts": int(time.time() * 1000)})

    await emit(f"시나리오 시작 (tracepoints={len(tracepoints)}개)")

    # Start load generators
    load_procs = await asyncio.to_thread(start_load_generators, scenario, ros_env)
    observed_nodes: list[str] = []
    node_snapshot_at: Optional[str] = None
    runtime_graph: dict[str, Any] | None = None
    runtime_graph_snapshot_at: Optional[str] = None
    runtime_graph_path: Optional[Path] = None
    runtime_graph_warnings: list[str] = []
    try:
        # Warmup
        await emit(f"워밍업 {scenario.warmup_sec}초 대기...")
        await asyncio.sleep(scenario.warmup_sec)

        # Capture runtime node snapshot before tracing starts.
        node_snapshot_at = datetime.now(timezone.utc).isoformat()
        try:
            observed_nodes = await asyncio.to_thread(_capture_runtime_nodes, 15, ros_env)
            if observed_nodes:
                await emit(f"런타임 노드 스냅샷: {len(observed_nodes)}개")
            else:
                await emit("런타임 노드 스냅샷: 0개 (현재 셸에서 노드가 보이지 않음)", "warn")
        except Exception as exc:
            await emit(f"런타임 노드 스냅샷 실패: {exc}", "warn")

        runtime_graph_snapshot_at = datetime.now(timezone.utc).isoformat()
        runtime_graph_path = scenario_dir / "runtime_graph.json"
        try:
            runtime_graph = await asyncio.to_thread(_capture_runtime_graph, ros_env=ros_env)
            runtime_graph["captured_at"] = runtime_graph_snapshot_at
            runtime_graph_path.write_text(
                json.dumps(runtime_graph, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            warnings_raw = runtime_graph.get("meta", {}).get("warnings", [])
            runtime_graph_warnings = [
                str(w).strip() for w in warnings_raw if isinstance(w, str) and w.strip()
            ]
            await emit(
                (
                    f"런타임 그래프 스냅샷 저장: nodes={len(runtime_graph.get('nodes', []))} "
                    f"topics={len(runtime_graph.get('topics', []))}"
                )
            )
            await queue.put({"type": "artifact", "name": f"B/{scenario.name}/runtime_graph.json"})
        except Exception as exc:
            runtime_graph = None
            await emit(f"런타임 그래프 스냅샷 실패: {exc}", "warn")

        # Start tracing
        await emit("LTTng 세션 시작")
        t_start = time.time()
        await asyncio.to_thread(_start_lttng_session, session_name, trace_dir, tracepoints, ros_env)

        # Collect
        await emit(f"트레이스 수집 중... ({scenario.duration_sec}초)")
        await asyncio.sleep(scenario.duration_sec)

        # Stop tracing
        await asyncio.to_thread(_stop_lttng_session, session_name, ros_env)
        await emit("LTTng 세션 종료")
    finally:
        # Ensure load generators are always cleaned up on failure paths.
        await asyncio.to_thread(stop_load_generators, load_procs)

    # Count events and bytes
    event_count: Optional[int] = None
    size_bytes = sum(f.stat().st_size for f in trace_dir.rglob("*") if f.is_file()) \
        if trace_dir.exists() else 0

    # Write scenario_meta.json
    import platform as _plat
    meta = ScenarioMeta(
        scenario=scenario.name,
        collected_at=datetime.now(timezone.utc).isoformat(),
        duration_sec=scenario.duration_sec,
        warmup_sec=scenario.warmup_sec,
        tracepoint_preset=scenario.tracepoint_preset.value,
        system={
            "rmw": os.environ.get("RMW_IMPLEMENTATION", "unknown"),
            "ros_distro": os.environ.get("ROS_DISTRO", "unknown"),
            "kernel": _plat.release(),
            "cpu_cores": os.cpu_count(),
            "platform": _plat.system(),
        },
        load_config={
            "stress_cpu_percent": scenario.load.stress_cpu_percent,
            "extra_publishers": scenario.load.extra_publishers,
        },
        tracepoints=tracepoints,
        trace_path=str(trace_dir),
        node_snapshot_at=node_snapshot_at,
        observed_nodes=observed_nodes,
        observed_node_count=len(observed_nodes),
        runtime_graph_snapshot_at=runtime_graph_snapshot_at,
        runtime_graph_path=str(runtime_graph_path) if runtime_graph_path and runtime_graph_path.exists() else None,
        runtime_graph_source=(
            str(runtime_graph.get("source", "runtime_snapshot"))
            if isinstance(runtime_graph, dict) else None
        ),
        runtime_graph_node_count=(
            len(runtime_graph.get("nodes", []))
            if isinstance(runtime_graph, dict) and isinstance(runtime_graph.get("nodes"), list)
            else None
        ),
        runtime_graph_topic_count=(
            len(runtime_graph.get("topics", []))
            if isinstance(runtime_graph, dict) and isinstance(runtime_graph.get("topics"), list)
            else None
        ),
        runtime_graph_warnings=runtime_graph_warnings,
        chains_covered=[],
        size_bytes=size_bytes,
    )
    meta_path = scenario_dir / "scenario_meta.json"
    meta_path.write_text(
        json.dumps(meta.model_dump(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    await emit(f"scenario_meta.json 저장 (trace 크기: {size_bytes//1024}KB)")
    await queue.put({"type": "artifact", "name": f"B/{scenario.name}/scenario_meta.json"})


# ─── Main entry point ────────────────────────────────────────────────────────

async def run_stage_b(
    session_id: str,
    scenarios: list[ScenarioConfig],
    queue: asyncio.Queue,
    *,
    ros_domain_id: Optional[int] = None,
    tracing_overlay_setup: Optional[str] = None,
    setup_scripts: Optional[list[str]] = None,
    rmw_implementation: Optional[str] = None,
) -> None:
    ros_env = _base_ros_env(ros_domain_id=ros_domain_id, rmw_implementation=rmw_implementation)
    await queue.put({"type": "log", "level": "info", "msg": f"Stage B 시작 (시나리오 {len(scenarios)}개)", "ts": int(time.time() * 1000)})

    await queue.put({"type": "log", "level": "info", "msg": "사전 점검: tracing-enabled ROS 환경 확인 중...", "ts": int(time.time() * 1000)})
    try:
        preflight = await asyncio.to_thread(
            _verify_tracing_preflight,
            ros_env=ros_env,
            tracing_overlay_setup=tracing_overlay_setup,
            setup_scripts=setup_scripts,
        )
    except Exception as exc:
        await queue.put({
            "type": "log",
            "level": "error",
            "msg": f"사전 점검 실패: {exc}",
            "ts": int(time.time() * 1000),
        })
        raise RuntimeError(f"Stage B preflight failed: {exc}") from exc
    probe = preflight.get("ros2_event_probe", "ok")
    probe_msg = "lttng UST ros2 이벤트 확인됨" if probe == "ok" else "⚠ ros2 이벤트 미검출 (워밍업 후 노드를 실행하세요)"
    await queue.put({
        "type": "log",
        "level": "info" if probe == "ok" else "warn",
        "msg": f"사전 점검 통과: {preflight.get('tracetools_status', 'Tracing enabled')}, {probe_msg}",
        "ts": int(time.time() * 1000),
    })

    failed_scenarios: list[str] = []

    for i, scenario in enumerate(scenarios):
        pct = int(10 + (i / len(scenarios)) * 85)
        await queue.put({"type": "progress", "stage": "B", "pct": pct})
        try:
            await run_scenario(session_id, scenario, queue, ros_env)
        except Exception as exc:
            failed_scenarios.append(scenario.name)
            await queue.put({"type": "log", "level": "error", "msg": f"[{scenario.name}] 실패: {exc}", "ts": int(time.time() * 1000)})
            continue

    if failed_scenarios:
        raise RuntimeError(
            "Stage B failed scenarios: " + ", ".join(failed_scenarios)
        )

    await queue.put({"type": "progress", "stage": "B", "pct": 100})
    await queue.put({"type": "log", "level": "info", "msg": "Stage B 완료", "ts": int(time.time() * 1000)})
