from __future__ import annotations

import importlib.util
import subprocess
from dataclasses import dataclass
from enum import Enum


class ProbeStatus(str, Enum):
    OK = "OK"
    WARN = "WARN"
    FAIL = "FAIL"


@dataclass(frozen=True)
class ProbeResult:
    name: str
    status: ProbeStatus
    message: str
    detail: str = ""


def probe_python_import(module_name: str) -> ProbeResult:
    if importlib.util.find_spec(module_name) is None:
        return ProbeResult(
            name=module_name,
            status=ProbeStatus.FAIL,
            message=f"{module_name} is not importable in backend Python environment",
        )
    return ProbeResult(name=module_name, status=ProbeStatus.OK, message="importable")


def probe_shell_command(name: str, args: list[str], timeout_sec: int = 10) -> ProbeResult:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout_sec)
    except FileNotFoundError:
        return ProbeResult(name=name, status=ProbeStatus.FAIL, message="command not found")
    except subprocess.TimeoutExpired:
        return ProbeResult(name=name, status=ProbeStatus.FAIL, message="command timed out")

    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        return ProbeResult(
            name=name,
            status=ProbeStatus.FAIL,
            message="command failed",
            detail=detail[:400],
        )
    return ProbeResult(name=name, status=ProbeStatus.OK, message="available")


def probe_real_evidence_toolchain() -> list[ProbeResult]:
    return [
        probe_shell_command("ros2", ["ros2", "--help"]),
        probe_shell_command("lttng", ["lttng", "--version"]),
        probe_shell_command("babeltrace2", ["babeltrace2", "--version"]),
        probe_python_import("tracetools_analysis"),
        probe_python_import("performance_report"),
    ]
