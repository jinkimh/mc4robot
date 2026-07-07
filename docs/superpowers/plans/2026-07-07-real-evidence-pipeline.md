# Real Evidence Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move MC4ROS2 from demo-seed MVP export to a verifiable B/C/D real-evidence pipeline with clear readiness diagnostics.

**Architecture:** Keep the current FastAPI stage/router structure. Add a small toolchain probe service used by Stage B preflight and export readiness, then add regression coverage for the demo and real-evidence boundaries.

**Tech Stack:** FastAPI, pytest, ROS2 Humble CLI, LTTng/Babeltrace2, tracetools_analysis, ApexAI performance_test/performance_report, Vite React.

---

## File Structure

- Create `mc4ros2/mc4ros2-web/backend/app/services/toolchain_probe.py`
  - Single responsibility: detect required host/Python tools and return structured probe results.
- Modify `mc4ros2/mc4ros2-web/backend/app/services/context_preflight.py`
  - Use the probe results before Stage B real runs.
- Modify `mc4ros2/mc4ros2-web/backend/app/artifacts/readiness.py`
  - Surface whether B/C/D artifacts are seed, synthetic, or real.
- Modify `mc4ros2/mc4ros2-web/backend/app/routers/export.py`
  - Keep demo seed available, but make readiness output explicit about evidence provenance.
- Create `mc4ros2/mc4ros2-web/backend/tests/test_toolchain_probe.py`
  - Unit tests for missing/available tool behavior.
- Extend `mc4ros2/mc4ros2-web/backend/tests/test_readiness_gate.py`
  - Regression tests for seed vs real evidence classification.
- Create `mc4ros2/mc4ros2-web/backend/tests/test_mvp_demo_e2e.py`
  - API-level test for create session, seed artifacts, readiness, acknowledge, export.
- Modify `mc4ros2/mc4ros2-web/USER_MANUAL_KO.md`
  - Add exact “real evidence setup” and “demo seed only” distinction.

---

### Task 1: Toolchain Probe Service

**Files:**
- Create: `mc4ros2/mc4ros2-web/backend/app/services/toolchain_probe.py`
- Test: `mc4ros2/mc4ros2-web/backend/tests/test_toolchain_probe.py`

- [ ] **Step 1: Write failing tests**

```python
# mc4ros2/mc4ros2-web/backend/tests/test_toolchain_probe.py

from app.services.toolchain_probe import ProbeStatus, probe_python_import, probe_shell_command


def test_probe_python_import_reports_missing_module():
    result = probe_python_import("module_that_should_not_exist_mc4ros2")

    assert result.name == "module_that_should_not_exist_mc4ros2"
    assert result.status == ProbeStatus.FAIL
    assert "not importable" in result.message


def test_probe_shell_command_reports_available_command(monkeypatch):
    class Completed:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(*args, **kwargs):
        return Completed()

    monkeypatch.setattr("subprocess.run", fake_run)

    result = probe_shell_command("lttng", ["lttng", "--version"])

    assert result.name == "lttng"
    assert result.status == ProbeStatus.OK
    assert result.message == "available"
```

- [ ] **Step 2: Verify tests fail**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
./.venv/bin/python -m pytest tests/test_toolchain_probe.py -q
```

Expected: import error for `app.services.toolchain_probe`.

- [ ] **Step 3: Implement the service**

```python
# mc4ros2/mc4ros2-web/backend/app/services/toolchain_probe.py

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
        return ProbeResult(name=name, status=ProbeStatus.FAIL, message="command failed", detail=detail[:400])
    return ProbeResult(name=name, status=ProbeStatus.OK, message="available")


def probe_real_evidence_toolchain() -> list[ProbeResult]:
    return [
        probe_shell_command("ros2", ["ros2", "--help"]),
        probe_shell_command("lttng", ["lttng", "--version"]),
        probe_shell_command("babeltrace2", ["babeltrace2", "--version"]),
        probe_python_import("tracetools_analysis"),
        probe_python_import("performance_report"),
    ]
```

- [ ] **Step 4: Verify tests pass**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
./.venv/bin/python -m pytest tests/test_toolchain_probe.py -q
```

Expected: `2 passed`.

- [ ] **Step 5: Commit**

```bash
git add mc4ros2/mc4ros2-web/backend/app/services/toolchain_probe.py mc4ros2/mc4ros2-web/backend/tests/test_toolchain_probe.py
git commit -m "feat: add real evidence toolchain probe"
```

---

### Task 2: Stage B Preflight Uses Toolchain Probe

**Files:**
- Modify: `mc4ros2/mc4ros2-web/backend/app/services/context_preflight.py`
- Test: `mc4ros2/mc4ros2-web/backend/tests/test_context_preflight.py`

- [ ] **Step 1: Write failing test for missing real-evidence dependencies**

```python
# mc4ros2/mc4ros2-web/backend/tests/test_context_preflight.py

from app.models.context import PreflightCheckStatus, PreflightRequest, PreflightStatus
from app.services.toolchain_probe import ProbeResult, ProbeStatus


def test_preflight_fails_when_real_evidence_toolchain_missing(monkeypatch):
    import app.services.context_preflight as preflight

    ctx = type(
        "Ctx",
        (),
        {
            "ros_domain_id": 0,
            "rmw_implementation": None,
            "ros_setup": "/opt/ros/humble/setup.bash",
            "extra_setups": [],
            "overlay_setup": None,
        },
    )()

    saved = {}

    monkeypatch.setattr(preflight.context_store, "get_context", lambda context_id: ctx)
    monkeypatch.setattr(preflight.context_store, "set_status", lambda *args, **kwargs: None)
    monkeypatch.setattr(preflight.context_store, "save_preflight", lambda context_id, result: saved.setdefault("result", result))
    monkeypatch.setattr(
        preflight,
        "probe_real_evidence_toolchain",
        lambda: [ProbeResult("tracetools_analysis", ProbeStatus.FAIL, "tracetools_analysis is not importable")],
    )

    result = preflight.run_context_preflight(
        "ctx-a",
        PreflightRequest(check_ros2_cli=False, check_lttng=False, check_tracing=False, check_graph=False),
    )

    assert result.status == PreflightStatus.INVALID
    assert result.checks["toolchain.tracetools_analysis"] == PreflightCheckStatus.FAIL
    assert "tracetools_analysis is not importable" in result.messages
```

- [ ] **Step 2: Run the targeted test and confirm failure**

```bash
cd mc4ros2/mc4ros2-web/backend
./.venv/bin/python -m pytest tests/test_context_preflight.py::test_preflight_fails_when_real_evidence_toolchain_missing -q
```

Expected: failure because `probe_real_evidence_toolchain` is not used by preflight.

- [ ] **Step 3: Add probe integration**

Add imports:

```python
from app.services.toolchain_probe import ProbeStatus, probe_real_evidence_toolchain
```

Inside `run_context_preflight()`, after `ros_env` is built:

```python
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
```

- [ ] **Step 4: Run preflight tests**

```bash
cd mc4ros2/mc4ros2-web/backend
./.venv/bin/python -m pytest tests/test_context_preflight.py tests/test_export_readiness_router.py -q
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add mc4ros2/mc4ros2-web/backend/app/services/context_preflight.py mc4ros2/mc4ros2-web/backend/tests/test_context_preflight.py
git commit -m "feat: gate real runs on toolchain preflight"
```

---

### Task 3: Readiness Distinguishes Seed, Synthetic, and Real Evidence

**Files:**
- Modify: `mc4ros2/mc4ros2-web/backend/app/artifacts/readiness.py`
- Test: `mc4ros2/mc4ros2-web/backend/tests/test_readiness_gate.py`

- [ ] **Step 1: Add failing readiness test**

```python
def test_seed_arrival_model_is_warning_not_real_evidence(tmp_path, monkeypatch):
    from app.artifacts.readiness import run_readiness

    write_required_ready_artifacts(tmp_path)
    write_yaml(
        tmp_path / "D" / "arrival_model.yaml",
        {
            "source": "sample_data",
            "topics": [{"name": "/camera/image", "rmw": "rmw_cyclonedds_cpp"}],
        },
    )
    patch_readiness_store(tmp_path, monkeypatch)

    result = run_readiness("session-a")

    assert result.overall_status == "PASS_WITH_WARNINGS"
    assert any(check.reason_code == "SAMPLE_EVIDENCE_USED" for check in result.checks)
```

- [ ] **Step 2: Run the test and confirm failure**

```bash
cd mc4ros2/mc4ros2-web/backend
./.venv/bin/python -m pytest tests/test_readiness_gate.py::test_seed_arrival_model_is_warning_not_real_evidence -q
```

Expected: failure until readiness emits the explicit provenance warning.

- [ ] **Step 3: Implement provenance warning**

In `readiness.py`, where `arrival_model.yaml` is loaded, add:

```python
source = str(arrival_model.get("source", "")).lower()
if source in {"sample_data", "synthetic", "seed"}:
    checks.append(ReadinessCheck(
        check_id="provenance.arrival_model",
        severity=ReadinessSeverity.WARN,
        status=ReadinessSeverity.WARN,
        affected_artifact="arrival_model.yaml",
        message=f"arrival_model.yaml uses non-real evidence source: {source}",
        reason_code="SAMPLE_EVIDENCE_USED",
        recommended_action="Run Stage D with performance_test and replace seed artifacts before treating the bundle as real evidence.",
    ))
```

- [ ] **Step 4: Run readiness tests**

```bash
cd mc4ros2/mc4ros2-web/backend
./.venv/bin/python -m pytest tests/test_readiness_gate.py -q
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add mc4ros2/mc4ros2-web/backend/app/artifacts/readiness.py mc4ros2/mc4ros2-web/backend/tests/test_readiness_gate.py
git commit -m "feat: flag non-real evidence in readiness"
```

---

### Task 4: MVP Demo E2E Regression Test

**Files:**
- Create: `mc4ros2/mc4ros2-web/backend/tests/test_mvp_demo_e2e.py`
- Modify if needed: `mc4ros2/mc4ros2-web/backend/app/routers/export.py`

- [ ] **Step 1: Write API-level demo flow test**

```python
# mc4ros2/mc4ros2-web/backend/tests/test_mvp_demo_e2e.py

import httpx
import pytest
import pytest_asyncio

from app.main import app


@pytest_asyncio.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as test_client:
        yield test_client


@pytest.mark.asyncio
async def test_demo_seed_readiness_acknowledge_export_flow(client):
    create_response = await client.post("/api/sessions", json={"name": "demo-e2e"})
    assert create_response.status_code in {200, 201}
    session_id = create_response.json()["id"]

    seed_response = await client.post(f"/api/session/{session_id}/export/demo-seed")
    assert seed_response.status_code == 200

    readiness_response = await client.get(f"/api/session/{session_id}/export/readiness")
    assert readiness_response.status_code == 200
    readiness = readiness_response.json()
    assert readiness["overall_status"] in {"PASS", "PASS_WITH_WARNINGS"}

    warning_ids = [
        check["check_id"]
        for check in readiness["checks"]
        if check["status"] == "WARN"
    ]
    if warning_ids:
        ack_response = await client.post(
            f"/api/session/{session_id}/export/acknowledge",
            json={"check_ids": warning_ids},
        )
        assert ack_response.status_code == 200

    export_response = await client.post(f"/api/session/{session_id}/export")
    assert export_response.status_code == 200
    assert export_response.headers["content-type"] in {
        "application/zip",
        "application/x-zip-compressed",
    }
```

- [ ] **Step 2: Run and confirm failure if the API shape differs**

```bash
cd mc4ros2/mc4ros2-web/backend
./.venv/bin/python -m pytest tests/test_mvp_demo_e2e.py -q
```

Expected: pass if current API shape is stable; otherwise update the test to the actual session creation response field.

- [ ] **Step 3: Fix only the API mismatch, not product behavior**

If session creation returns `session_id` instead of `id`, change:

```python
session_id = create_response.json()["id"]
```

to:

```python
session_id = create_response.json().get("id") or create_response.json()["session_id"]
```

- [ ] **Step 4: Run backend suite**

```bash
cd mc4ros2/mc4ros2-web/backend
./.venv/bin/python -m pytest -q
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add mc4ros2/mc4ros2-web/backend/tests/test_mvp_demo_e2e.py
git commit -m "test: cover mvp demo export flow"
```

---

### Task 5: Korean User Manual Update

**Files:**
- Modify: `mc4ros2/mc4ros2-web/USER_MANUAL_KO.md`

- [ ] **Step 1: Add real evidence section**

Add:

```markdown
## Demo Seed와 Real Evidence의 차이

`Load Demo Seed`는 MVP 화면과 ZIP 생성 흐름을 빠르게 확인하기 위한 기능입니다. 이 결과는 Stage B/C/D를 실제 ROS2 tracing/performance_test로 실행한 산출물이 아니므로 논문용 또는 최종 검증용 evidence로 취급하면 안 됩니다.

Real Evidence 모드로 전환하려면 다음 조건이 모두 필요합니다.

```bash
cd /home/jin/prj_ws/mc4robot/mc4ros2
./scripts/enable_all_tools.sh --install-system
cd mc4ros2-web/backend
./.venv/bin/python -c "import tracetools_analysis; import performance_report"
source /opt/ros/humble/setup.bash
ros2 run tracetools status
```

기대 상태:

- `tracetools_analysis` import 성공
- `performance_report` import 성공
- `lttng --version` 성공
- `babeltrace2 --version` 성공
- tracing 상태가 enabled 또는 Stage B 실행 시 자동 활성화 가능 상태
```

- [ ] **Step 2: Verify markdown renders as plain text**

Run:

```bash
sed -n '/Demo Seed와 Real Evidence의 차이/,+40p' mc4ros2/mc4ros2-web/USER_MANUAL_KO.md
```

Expected: commands and bullets are readable.

- [ ] **Step 3: Commit**

```bash
git add mc4ros2/mc4ros2-web/USER_MANUAL_KO.md
git commit -m "docs: explain real evidence setup"
```

---

### Task 6: Final Verification and Push

**Files:**
- No source files unless prior tasks reveal failures.

- [ ] **Step 1: Run backend tests**

```bash
cd mc4ros2/mc4ros2-web/backend
./.venv/bin/python -m pytest
```

Expected: all tests pass.

- [ ] **Step 2: Run frontend build**

```bash
cd mc4ros2/mc4ros2-web/frontend
npm run build
```

Expected: build succeeds. The current Vite chunk-size warning is acceptable unless a new error appears.

- [ ] **Step 3: Inspect git state**

```bash
git status --short --branch
```

Expected: branch ahead of `origin/main` by the new commits, with no unstaged source changes.

- [ ] **Step 4: Push**

```bash
git push
```

Expected: `main` updates on `git@github.com:jinkimh/mc4robot.git`.

---

## Self-Review

**Spec coverage:** This plan covers the immediate post-MVP gap: B/C/D toolchain readiness, provenance clarity, demo regression, and user-facing setup instructions. It does not implement the full formal verification backend or scheduling proof generator.

**Placeholder scan:** No task uses TBD-style placeholders. Each task has file paths, test commands, expected results, and concrete snippets.

**Type consistency:** `ProbeStatus`, `ProbeResult`, `probe_real_evidence_toolchain()`, and readiness `reason_code` names are consistent across tasks.
