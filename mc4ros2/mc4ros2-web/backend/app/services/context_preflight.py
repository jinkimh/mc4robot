"""Shared execution-context preflight checks."""

from __future__ import annotations

import os
import subprocess
from typing import Optional

from app.artifacts.context_store import context_store
from app.models.context import (
    ContextStatus,
    PreflightCheckStatus,
    PreflightRequest,
    PreflightResult,
    PreflightStatus,
)
from app.stages.b_runner import verify_tracing_preflight
from app.services.toolchain_probe import ProbeStatus, probe_real_evidence_toolchain


def _build_ros_env(
    *,
    ros_domain_id: int,
    rmw_implementation: Optional[str],
) -> dict[str, str]:
    env = os.environ.copy()
    env["ROS_DOMAIN_ID"] = str(ros_domain_id)
    if rmw_implementation:
        env["RMW_IMPLEMENTATION"] = rmw_implementation
    return env


def run_context_preflight(
    context_id: str,
    req: Optional[PreflightRequest] = None,
) -> PreflightResult:
    check_req = req or PreflightRequest()
    ctx = context_store.get_context(context_id)
    if not ctx:
        raise ValueError(f"Context not found: {context_id}")

    context_store.set_status(context_id, ContextStatus.VALIDATING)

    checks: dict[str, PreflightCheckStatus] = {}
    messages: list[str] = []
    has_fail = False
    ros_env = _build_ros_env(
        ros_domain_id=ctx.ros_domain_id,
        rmw_implementation=ctx.rmw_implementation,
    )

    for probe in probe_real_evidence_toolchain():
        check_id = f"toolchain.{probe.name}"
        if probe.status == ProbeStatus.OK:
            checks[check_id] = PreflightCheckStatus.OK
        elif probe.status == ProbeStatus.WARN:
            checks[check_id] = PreflightCheckStatus.WARN
        else:
            checks[check_id] = PreflightCheckStatus.FAIL
            has_fail = True
        messages.append(probe.message if not probe.detail else f"{probe.message}: {probe.detail}")

    if check_req.check_ros2_cli:
        try:
            p = subprocess.run(["ros2", "--help"], capture_output=True, text=True, env=ros_env, timeout=10)
            if p.returncode == 0:
                checks["ros2_cli"] = PreflightCheckStatus.OK
                messages.append("ros2 CLI available")
            else:
                checks["ros2_cli"] = PreflightCheckStatus.FAIL
                has_fail = True
                detail = (p.stderr or p.stdout or "unknown error").strip()
                messages.append(f"ros2 CLI unavailable: {detail[:180]}")
        except subprocess.TimeoutExpired:
            checks["ros2_cli"] = PreflightCheckStatus.FAIL
            has_fail = True
            messages.append("ros2 CLI check timeout")

    if check_req.check_tracing or check_req.check_lttng:
        try:
            setup_scripts = [ctx.ros_setup, *ctx.extra_setups]
            preflight = verify_tracing_preflight(
                ros_env=ros_env,
                tracing_overlay_setup=ctx.overlay_setup,
                setup_scripts=setup_scripts,
            )
            checks["tracing_enabled"] = PreflightCheckStatus.OK
            checks["lttng_sessiond"] = PreflightCheckStatus.OK
            probe = preflight.get("ros2_event_probe", "ok")
            if probe == "ok":
                checks["ros2_ust_events"] = PreflightCheckStatus.OK
                messages.append("Tracing enabled and ros2 UST events visible")
            else:
                checks["ros2_ust_events"] = PreflightCheckStatus.WARN
                messages.append("Tracing enabled but no live ros2 UST events yet")
        except Exception as exc:
            checks["tracing_enabled"] = PreflightCheckStatus.FAIL
            checks["lttng_sessiond"] = PreflightCheckStatus.FAIL
            has_fail = True
            messages.append(str(exc))

    if check_req.check_graph:
        node_cmd = ["ros2", "node", "list", "--no-daemon", "--spin-time", "1.5", "-a"]
        try:
            p = subprocess.run(node_cmd, capture_output=True, text=True, env=ros_env, timeout=10)
            if p.returncode != 0:
                checks["graph_visibility"] = PreflightCheckStatus.FAIL
                has_fail = True
                detail = (p.stderr or p.stdout or "unknown error").strip()
                messages.append(f"graph check failed: {detail[:180]}")
            else:
                nodes = [line.strip() for line in p.stdout.splitlines() if line.strip()]
                effective = [n for n in nodes if not n.startswith("/_ros2cli")]
                if effective:
                    checks["graph_visibility"] = PreflightCheckStatus.OK
                    messages.append(f"Runtime graph visible: nodes={len(effective)}")
                else:
                    checks["graph_visibility"] = PreflightCheckStatus.WARN
                    messages.append("No runtime nodes visible yet")
        except subprocess.TimeoutExpired:
            checks["graph_visibility"] = PreflightCheckStatus.FAIL
            has_fail = True
            messages.append("graph check timeout")

    result = PreflightResult(
        status=PreflightStatus.INVALID if has_fail else PreflightStatus.READY,
        checks=checks,
        messages=messages,
    )
    context_store.save_preflight(context_id, result)
    return result
