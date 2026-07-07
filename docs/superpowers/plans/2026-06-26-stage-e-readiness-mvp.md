# Stage E Readiness MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the MVP path from local ROS2 workspace artifacts to a gated, explainable `stage_e_input.zip` with readiness, provenance, uncertainty, and evidence index artifacts.

**Architecture:** Keep the current FastAPI/Vite app and replace the thin export checklist with a typed readiness engine that reads Stage A-D artifacts from the session store, emits `readiness_result.json` and `evidence_index.json`, and blocks export on FAIL or unacknowledged WARN results. Stage runners can keep their current behavior at first; this plan adds compatibility adapters that tolerate current artifact shapes while introducing the new contract fields needed by the requirements.

**Tech Stack:** FastAPI, Pydantic v2, pytest, PyYAML, ZIP export, Vite React, TypeScript, Tailwind.

---

## Scope Check

The requirements cover several independent systems: static/runtime ROS2 discovery, live trace execution, trace reduction, communication calibration, readiness, provenance, uncertainty, and frontend review workflows. This plan implements the requirement document's MVP section: artifact contract foundation, imported/sample evidence readiness, provenance/evidence indexing, uncertainty aggregation, readiness gate, and gated Stage E export.

Live `ros2_tracing` execution, full `performance_test` communication calibration, and RMW comparison are deferred because the requirements explicitly allow the MVP to prioritize imported/sample trace data and the Stage E evidence package.

## File Structure

- Create `mc4ros2/mc4ros2-web/backend/app/models/evidence.py`: shared Pydantic models for provenance records, uncertainty flags, readiness checks, acknowledgements, and evidence index output.
- Create `mc4ros2/mc4ros2-web/backend/app/artifacts/io.py`: small YAML/JSON/CSV/Markdown read/write helpers used by readiness and export code.
- Create `mc4ros2/mc4ros2-web/backend/app/artifacts/evidence.py`: deterministic evidence-index builder over current session artifacts.
- Create `mc4ros2/mc4ros2-web/backend/app/artifacts/readiness.py`: Stage E readiness gate with requirement-level checks and status aggregation.
- Modify `mc4ros2/mc4ros2-web/backend/app/artifacts/checklist.py`: compatibility wrapper returning the existing checklist shape from the new readiness result.
- Modify `mc4ros2/mc4ros2-web/backend/app/routers/export.py`: expose readiness and acknowledgement APIs, write readiness artifacts before export, and block unacknowledged WARNs.
- Modify `mc4ros2/mc4ros2-web/backend/app/routers/artifacts.py`: register new artifacts and mark JSON/YAML user edits as overrides in the evidence index.
- Modify `mc4ros2/mc4ros2-web/backend/app/export/bundler.py`: include `verification_contract.yaml`, `timing_bounds.yaml`, `readiness_result.json`, `evidence_index.json`, command logs, and existing artifacts.
- Modify `mc4ros2/mc4ros2-web/frontend/src/types/index.ts`: add readiness/evidence TypeScript types.
- Modify `mc4ros2/mc4ros2-web/frontend/src/api/pipeline.ts`: add readiness and acknowledgement API calls.
- Modify `mc4ros2/mc4ros2-web/frontend/src/stages/Export/index.tsx`: show readiness reasons, uncertainty flags, acknowledgements, and gated export state.
- Add/replace tests under `mc4ros2/mc4ros2-web/backend/tests/`: focused pytest coverage for readiness, evidence index, artifact override marking, and export gating.

## Artifact Contract Used By This Plan

The readiness engine must support current generated artifacts and the stricter MVP fields below. Existing stage output can be upgraded gradually by later tasks, but export must evaluate these fields now:

```yaml
# A/chains.yaml
chains:
  - id: chain_a
    name: Camera to command
    deadline_ms: 100
    nodes: ["/camera_node", "/detector_node"]
    topics: ["/camera/image", "/cmd_vel"]
    trigger: {type: periodic, period_ms: 33}
    approved: true
```

```yaml
# A/qos_contract.yaml
version: "1.0"
analysis_scope:
  rmw: rmw_cyclonedds_cpp
contracts:
  - topic: /camera/image
    reliability: reliable
    durability: volatile
    depth: 10
    source: runtime_cli
    user_override: false
```

```yaml
# A/verification_contract.yaml
version: "1.0"
contract_id: vc_chain_a
approved: true
properties:
  - id: prop_chain_a_deadline
    chain_id: chain_a
    type: deadline
    expression: "chain_a.e2e_ms <= 100"
    deadline_source: user_input
assumptions:
  executor_model: single_threaded
  callback_group_semantics: mutually_exclusive
  scheduling: default_executor
  communication: observed_arrival
  environment:
    rmw: rmw_cyclonedds_cpp
```

```yaml
# C/timing_bounds.yaml
version: "1.0"
policy:
  percentile: p99.9
  margin_pct: 20
  minimum_sample_count: 1000
  policy_id: default-p99.9-margin20
  generated_at: "2026-06-26T00:00:00Z"
chains:
  - chain_id: chain_a
    e2e_bound_ms: 76
    bound_kind: observed_worst
    confidence: medium
tasks:
  - task_id: cb_camera
    wcet_us: 3000
    bound_kind: observed_worst
    sample_count: 1500
    confidence: high
```

```json
// export/readiness_result.json
{
  "overall_status": "PASS_WITH_WARNINGS",
  "generated_at": "2026-06-26T00:00:00Z",
  "checks": [
    {
      "check_id": "sample_count.cb_camera",
      "severity": "WARN",
      "status": "WARN",
      "affected_artifact": "tasks.yaml",
      "affected_entity": "cb_camera",
      "message": "Task cb_camera has sample_count=50 below minimum_sample_count=1000",
      "reason_code": "LOW_SAMPLE_COUNT",
      "recommended_action": "Collect more trace samples or acknowledge the uncertainty before export.",
      "acknowledged": false,
      "uncertainty_flags": ["low_sample_count"],
      "timestamp": "2026-06-26T00:00:00Z"
    }
  ]
}
```

## Task 1: Backend Evidence And Readiness Models

**Files:**
- Create: `mc4ros2/mc4ros2-web/backend/app/models/evidence.py`
- Test: `mc4ros2/mc4ros2-web/backend/tests/test_evidence_models.py`

- [ ] **Step 1: Write the failing model tests**

Create `mc4ros2/mc4ros2-web/backend/tests/test_evidence_models.py`:

```python
"""Tests for evidence, uncertainty, and readiness models."""

from app.models.evidence import (
    EvidenceIndex,
    EvidenceRecord,
    ReadinessCheck,
    ReadinessResult,
    ReadinessSeverity,
    SourceType,
    UncertaintyFlag,
)


def test_readiness_result_fails_if_any_fail_check():
    result = ReadinessResult.from_checks([
        ReadinessCheck(
            check_id="chains.deadline.chain_a",
            severity=ReadinessSeverity.FAIL,
            status=ReadinessSeverity.FAIL,
            affected_artifact="chains.yaml",
            affected_entity="chain_a",
            message="Chain chain_a has no deadline_ms.",
            reason_code="MISSING_CHAIN_DEADLINE",
            recommended_action="Set deadline_ms in chains.yaml.",
        )
    ])

    assert result.overall_status == "FAIL"
    assert result.has_blocking_failures is True
    assert result.has_unacknowledged_warnings is False


def test_readiness_result_requires_warning_acknowledgement():
    result = ReadinessResult.from_checks([
        ReadinessCheck(
            check_id="sample_count.cb1",
            severity=ReadinessSeverity.WARN,
            status=ReadinessSeverity.WARN,
            affected_artifact="tasks.yaml",
            affected_entity="cb1",
            message="Task cb1 has low sample count.",
            reason_code="LOW_SAMPLE_COUNT",
            recommended_action="Collect more samples or acknowledge this warning.",
            uncertainty_flags=[UncertaintyFlag.LOW_SAMPLE_COUNT],
        )
    ])

    assert result.overall_status == "PASS_WITH_WARNINGS"
    assert result.has_blocking_failures is False
    assert result.has_unacknowledged_warnings is True


def test_acknowledged_warning_does_not_block_export():
    result = ReadinessResult.from_checks([
        ReadinessCheck(
            check_id="uncertainty.sample_trace",
            severity=ReadinessSeverity.WARN,
            status=ReadinessSeverity.WARN,
            affected_artifact="scenario_meta.json",
            affected_entity="sample_trace",
            message="Sample trace data is being used.",
            reason_code="SAMPLE_TRACE_USED",
            recommended_action="Acknowledge sample trace use before export.",
            acknowledged=True,
            uncertainty_flags=[UncertaintyFlag.SAMPLE_TRACE],
        )
    ])

    assert result.overall_status == "PASS_WITH_WARNINGS"
    assert result.has_unacknowledged_warnings is False


def test_evidence_index_serializes_records():
    record = EvidenceRecord(
        artifact_path="A/graph.json",
        pointer="/nodes/0/id",
        value_summary="/camera_node",
        source_type=SourceType.STATIC_SOURCE,
        source_reference="src/camera.cpp:12",
        confidence="medium",
        uncertainty_flags=[UncertaintyFlag.MISSING_RUNTIME_DATA],
    )
    index = EvidenceIndex(records=[record])

    dumped = index.model_dump(mode="json")

    assert dumped["records"][0]["source_type"] == "static_source"
    assert dumped["records"][0]["uncertainty_flags"] == ["missing_runtime_data"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_evidence_models.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.evidence'`.

- [ ] **Step 3: Add evidence/readiness models**

Create `mc4ros2/mc4ros2-web/backend/app/models/evidence.py`:

```python
"""Evidence, uncertainty, and Stage E readiness data models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


class SourceType(str, Enum):
    STATIC_SOURCE = "static_source"
    RUNTIME_CLI = "runtime_cli"
    TRACE = "trace"
    PERFORMANCE_TEST = "performance_test"
    USER_OVERRIDE = "user_override"
    SAMPLE_DATA = "sample_data"
    DERIVED = "derived"
    UNKNOWN = "unknown"


class UncertaintyFlag(str, Enum):
    LOW_SAMPLE_COUNT = "low_sample_count"
    MISSING_RUNTIME_DATA = "missing_runtime_data"
    STATIC_RUNTIME_CONFLICT = "static_runtime_conflict"
    TRACE_COVERAGE_GAP = "trace_coverage_gap"
    MOCKED_INPUT = "mocked_input"
    SAMPLE_TRACE = "sample_trace"
    HEAVY_TAIL_DISTRIBUTION = "heavy_tail_distribution"
    ESTIMATED_BLOCKING = "estimated_blocking"
    UNKNOWN_EXECUTOR_SEMANTICS = "unknown_executor_semantics"
    UNKNOWN_CALLBACK_GROUP_SEMANTICS = "unknown_callback_group_semantics"
    EMPIRICAL_ESTIMATE_USED_AS_BOUND = "empirical_estimate_used_as_bound"
    ACCELERATOR_DEPENDENCY_UNMODELED = "accelerator_dependency_unmodeled"
    DERIVED_QOS_DEFAULT = "derived_qos_default"
    MANUAL_OVERRIDE = "manual_override"
    PARTIAL_SCENARIO_FAILURE = "partial_scenario_failure"


class ReadinessSeverity(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    WARN = "WARN"
    INFO = "INFO"


class EvidenceRecord(BaseModel):
    artifact_path: str
    pointer: str
    value_summary: str
    source_type: SourceType = SourceType.UNKNOWN
    source_reference: str = ""
    generated_command: str | None = None
    exit_status: int | None = None
    tool_version: str | None = None
    parser_version: str | None = None
    confidence: str = "unknown"
    uncertainty_flags: list[UncertaintyFlag] = Field(default_factory=list)
    generated_at: str = Field(default_factory=utc_now_iso)


class EvidenceIndex(BaseModel):
    version: str = "1.0"
    generated_at: str = Field(default_factory=utc_now_iso)
    records: list[EvidenceRecord] = Field(default_factory=list)


class ReadinessCheck(BaseModel):
    check_id: str
    severity: ReadinessSeverity
    status: ReadinessSeverity
    affected_artifact: str
    affected_entity: str = ""
    message: str
    reason_code: str
    recommended_action: str
    acknowledged: bool = False
    uncertainty_flags: list[UncertaintyFlag] = Field(default_factory=list)
    timestamp: str = Field(default_factory=utc_now_iso)
    details: dict[str, Any] = Field(default_factory=dict)


class ReadinessResult(BaseModel):
    version: str = "1.0"
    overall_status: str
    generated_at: str = Field(default_factory=utc_now_iso)
    checks: list[ReadinessCheck] = Field(default_factory=list)

    @property
    def has_blocking_failures(self) -> bool:
        return any(check.status == ReadinessSeverity.FAIL for check in self.checks)

    @property
    def has_unacknowledged_warnings(self) -> bool:
        return any(
            check.status == ReadinessSeverity.WARN and not check.acknowledged
            for check in self.checks
        )

    @classmethod
    def from_checks(cls, checks: list[ReadinessCheck]) -> "ReadinessResult":
        if any(check.status == ReadinessSeverity.FAIL for check in checks):
            status = "FAIL"
        elif any(check.status == ReadinessSeverity.WARN for check in checks):
            status = "PASS_WITH_WARNINGS"
        else:
            status = "PASS"
        return cls(overall_status=status, checks=checks)
```

- [ ] **Step 4: Run model tests to verify they pass**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_evidence_models.py -v
```

Expected: PASS, 4 tests.

- [ ] **Step 5: Commit**

```bash
git add mc4ros2/mc4ros2-web/backend/app/models/evidence.py mc4ros2/mc4ros2-web/backend/tests/test_evidence_models.py
git commit -m "feat: add evidence readiness models"
```

## Task 2: Shared Artifact IO Helpers

**Files:**
- Create: `mc4ros2/mc4ros2-web/backend/app/artifacts/io.py`
- Test: `mc4ros2/mc4ros2-web/backend/tests/test_artifact_io.py`

- [ ] **Step 1: Write failing IO tests**

Create `mc4ros2/mc4ros2-web/backend/tests/test_artifact_io.py`:

```python
"""Tests for artifact IO helpers."""

from pathlib import Path

from app.artifacts.io import dump_artifact, load_artifact, summarize_value, yaml_path_join


def test_load_artifact_returns_empty_dict_for_missing_file(tmp_path: Path):
    assert load_artifact(tmp_path / "missing.yaml") == {}


def test_dump_and_load_yaml_roundtrip(tmp_path: Path):
    path = tmp_path / "chains.yaml"
    dump_artifact(path, {"chains": [{"id": "chain_a"}]})

    assert load_artifact(path) == {"chains": [{"id": "chain_a"}]}


def test_dump_and_load_json_roundtrip(tmp_path: Path):
    path = tmp_path / "graph.json"
    dump_artifact(path, {"nodes": [{"id": "/camera"}]})

    assert load_artifact(path) == {"nodes": [{"id": "/camera"}]}


def test_summarize_value_limits_large_structures():
    value = {"nodes": [{"id": f"/node_{i}"} for i in range(50)]}

    summary = summarize_value(value)

    assert len(summary) <= 160
    assert summary.endswith("...")


def test_yaml_path_join_uses_slash_path():
    assert yaml_path_join("contracts", 0, "topic") == "/contracts/0/topic"
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_artifact_io.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.artifacts.io'`.

- [ ] **Step 3: Add artifact IO implementation**

Create `mc4ros2/mc4ros2-web/backend/app/artifacts/io.py`:

```python
"""Artifact read/write helpers shared by readiness, evidence, and export code."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml


def load_artifact(path: Path) -> Any:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        return json.loads(text)
    if path.suffix in {".yaml", ".yml"}:
        return yaml.safe_load(text) or {}
    if path.suffix == ".csv":
        return text
    return text


def dump_artifact(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".json":
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return
    if path.suffix in {".yaml", ".yml"}:
        path.write_text(yaml.dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return
    path.write_text(str(data), encoding="utf-8")


def summarize_value(value: Any, limit: int = 160) -> str:
    if isinstance(value, str):
        raw = value
    else:
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True)
    if len(raw) <= limit:
        return raw
    return raw[: max(0, limit - 3)] + "..."


def yaml_path_join(*parts: str | int) -> str:
    return "/" + "/".join(str(part).replace("/", "~1") for part in parts)
```

- [ ] **Step 4: Run IO tests**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_artifact_io.py -v
```

Expected: PASS, 5 tests.

- [ ] **Step 5: Commit**

```bash
git add mc4ros2/mc4ros2-web/backend/app/artifacts/io.py mc4ros2/mc4ros2-web/backend/tests/test_artifact_io.py
git commit -m "feat: add artifact io helpers"
```

## Task 3: Evidence Index Builder

**Files:**
- Create: `mc4ros2/mc4ros2-web/backend/app/artifacts/evidence.py`
- Test: `mc4ros2/mc4ros2-web/backend/tests/test_evidence_index.py`

- [ ] **Step 1: Write failing evidence-index tests**

Create `mc4ros2/mc4ros2-web/backend/tests/test_evidence_index.py`:

```python
"""Tests for evidence_index.json generation."""

from pathlib import Path
from unittest.mock import MagicMock

import yaml

from app.models.evidence import SourceType, UncertaintyFlag


def patch_evidence_store(tmp_path: Path, monkeypatch):
    import app.artifacts.evidence as mod

    store = MagicMock()
    store.get_stage_dir.side_effect = lambda session_id, stage: tmp_path / stage
    monkeypatch.setattr(mod, "session_store", store)


def write_yaml(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def test_evidence_index_records_stage_artifact_fields(tmp_path, monkeypatch):
    from app.artifacts.evidence import build_evidence_index

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_evidence_store(tmp_path, monkeypatch)
    write_yaml(tmp_path / "A" / "qos_contract.yaml", {
        "contracts": [
            {"topic": "/camera/image", "source": "runtime_cli", "confidence": "high"}
        ]
    })

    index = build_evidence_index("session-a")

    records = [r for r in index.records if r.artifact_path == "A/qos_contract.yaml"]
    assert any(r.pointer == "/contracts/0/topic" for r in records)
    assert any(r.source_type == SourceType.RUNTIME_CLI for r in records)


def test_evidence_index_marks_user_override_uncertainty(tmp_path, monkeypatch):
    from app.artifacts.evidence import build_evidence_index

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_evidence_store(tmp_path, monkeypatch)
    write_yaml(tmp_path / "C" / "timing_bounds.yaml", {
        "tasks": [
            {
                "task_id": "cb_camera",
                "wcet_us": 3000,
                "bound_kind": "user_override",
                "source": "user_override",
                "confidence": "medium",
            }
        ]
    })

    index = build_evidence_index("session-a")

    task_records = [r for r in index.records if r.pointer.startswith("/tasks/0")]
    assert any(r.source_type == SourceType.USER_OVERRIDE for r in task_records)
    assert any(UncertaintyFlag.MANUAL_OVERRIDE in r.uncertainty_flags for r in task_records)
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_evidence_index.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.artifacts.evidence'`.

- [ ] **Step 3: Add evidence index builder**

Create `mc4ros2/mc4ros2-web/backend/app/artifacts/evidence.py`:

```python
"""Build evidence_index.json from session artifacts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.artifacts.io import dump_artifact, load_artifact, summarize_value, yaml_path_join
from app.artifacts.store import session_store
from app.models.evidence import EvidenceIndex, EvidenceRecord, SourceType, UncertaintyFlag


_STAGE_ARTIFACTS: list[tuple[str, str]] = [
    ("A", "graph.json"),
    ("A", "chains.yaml"),
    ("A", "qos_contract.yaml"),
    ("A", "verification_contract.yaml"),
    ("B", "scenario_meta.json"),
    ("C", "tasks.yaml"),
    ("C", "e2e.csv"),
    ("C", "timing_bounds.yaml"),
    ("C", "bounds_report.md"),
    ("D", "arrival_model.yaml"),
    ("D", "rmw_sensitivity.md"),
    ("export", "pipeline_summary.md"),
]


def _source_type(raw: Any) -> SourceType:
    if isinstance(raw, str):
        normalized = raw.lower()
        for item in SourceType:
            if normalized == item.value:
                return item
    return SourceType.UNKNOWN


def _flags_for_value(value: Any, inherited_source: SourceType) -> list[UncertaintyFlag]:
    flags: set[UncertaintyFlag] = set()
    if inherited_source == SourceType.USER_OVERRIDE:
        flags.add(UncertaintyFlag.MANUAL_OVERRIDE)
    if isinstance(value, dict):
        if value.get("user_override") is True or value.get("bound_kind") == "user_override":
            flags.add(UncertaintyFlag.MANUAL_OVERRIDE)
        if value.get("source") == "sample_data" or value.get("source_type") == "sample_data":
            flags.add(UncertaintyFlag.SAMPLE_TRACE)
        confidence = str(value.get("confidence", "")).lower()
        if confidence == "low":
            flags.add(UncertaintyFlag.LOW_SAMPLE_COUNT)
        for raw_flag in value.get("uncertainty_flags", []) or []:
            try:
                flags.add(UncertaintyFlag(raw_flag))
            except ValueError:
                continue
    return sorted(flags, key=lambda item: item.value)


def _walk_records(
    artifact_path: str,
    value: Any,
    pointer_parts: tuple[str | int, ...] = (),
    inherited_source: SourceType = SourceType.UNKNOWN,
) -> list[EvidenceRecord]:
    if isinstance(value, dict):
        current_source = _source_type(value.get("source") or value.get("source_type")) or inherited_source
        records: list[EvidenceRecord] = []
        for key, child in value.items():
            records.extend(_walk_records(artifact_path, child, (*pointer_parts, key), current_source))
        if pointer_parts:
            records.append(
                EvidenceRecord(
                    artifact_path=artifact_path,
                    pointer=yaml_path_join(*pointer_parts),
                    value_summary=summarize_value(value),
                    source_type=current_source,
                    source_reference=str(value.get("source_reference", "")),
                    generated_command=value.get("command"),
                    exit_status=value.get("exit_status"),
                    tool_version=value.get("tool_version"),
                    parser_version=value.get("parser_version"),
                    confidence=str(value.get("confidence", "unknown")),
                    uncertainty_flags=_flags_for_value(value, current_source),
                )
            )
        return records
    if isinstance(value, list):
        records = []
        for index, child in enumerate(value):
            records.extend(_walk_records(artifact_path, child, (*pointer_parts, index), inherited_source))
        return records
    return [
        EvidenceRecord(
            artifact_path=artifact_path,
            pointer=yaml_path_join(*pointer_parts) if pointer_parts else "/",
            value_summary=summarize_value(value),
            source_type=inherited_source,
            confidence="unknown",
            uncertainty_flags=_flags_for_value(value, inherited_source),
        )
    ]


def _artifact_path(session_id: str, stage: str, name: str) -> Path:
    return session_store.get_stage_dir(session_id, stage) / name


def build_evidence_index(session_id: str) -> EvidenceIndex:
    records: list[EvidenceRecord] = []
    for stage, name in _STAGE_ARTIFACTS:
        path = _artifact_path(session_id, stage, name)
        if not path.exists():
            continue
        artifact_path = f"{stage}/{name}"
        data = load_artifact(path)
        if isinstance(data, str):
            records.append(
                EvidenceRecord(
                    artifact_path=artifact_path,
                    pointer="/",
                    value_summary=summarize_value(data),
                    source_type=SourceType.DERIVED,
                )
            )
        else:
            records.extend(_walk_records(artifact_path, data))
    return EvidenceIndex(records=records)


def write_evidence_index(session_id: str) -> EvidenceIndex:
    index = build_evidence_index(session_id)
    path = session_store.get_stage_dir(session_id, "export") / "evidence_index.json"
    dump_artifact(path, index.model_dump(mode="json"))
    return index
```

- [ ] **Step 4: Run evidence-index tests**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_evidence_index.py -v
```

Expected: PASS, 2 tests.

- [ ] **Step 5: Commit**

```bash
git add mc4ros2/mc4ros2-web/backend/app/artifacts/evidence.py mc4ros2/mc4ros2-web/backend/tests/test_evidence_index.py
git commit -m "feat: build evidence index"
```

## Task 4: Stage E Readiness Engine

**Files:**
- Create: `mc4ros2/mc4ros2-web/backend/app/artifacts/readiness.py`
- Test: `mc4ros2/mc4ros2-web/backend/tests/test_readiness_gate.py`
- Modify: `mc4ros2/mc4ros2-web/backend/app/artifacts/checklist.py`

- [ ] **Step 1: Write failing readiness tests**

Create `mc4ros2/mc4ros2-web/backend/tests/test_readiness_gate.py`:

```python
"""Tests for the Stage E readiness gate."""

from pathlib import Path
from unittest.mock import MagicMock

import yaml


def patch_readiness_store(tmp_path: Path, monkeypatch):
    import app.artifacts.readiness as readiness
    import app.artifacts.checklist as checklist

    store = MagicMock()
    store.get_stage_dir.side_effect = lambda session_id, stage: tmp_path / stage
    monkeypatch.setattr(readiness, "session_store", store)
    monkeypatch.setattr(checklist, "session_store", store)


def write_yaml(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_minimal_ready_session(root: Path) -> None:
    for stage in ["A", "B", "C", "D", "export"]:
        (root / stage).mkdir(exist_ok=True)
    write_text(root / "A" / "graph.json", '{"nodes": [], "topics": [], "services": [], "meta": {"rmw": "rmw_cyclonedds_cpp"}}')
    write_yaml(root / "A" / "chains.yaml", {
        "chains": [{
            "id": "chain_a",
            "name": "Camera chain",
            "deadline_ms": 100,
            "nodes": ["/camera_node"],
            "topics": ["/camera/image"],
            "approved": True,
        }]
    })
    write_yaml(root / "A" / "qos_contract.yaml", {
        "analysis_scope": {"rmw": "rmw_cyclonedds_cpp"},
        "contracts": [{"topic": "/camera/image", "reliability": "reliable", "depth": 10}]
    })
    write_yaml(root / "A" / "verification_contract.yaml", {
        "approved": True,
        "properties": [{"id": "prop_a", "chain_id": "chain_a", "type": "deadline"}],
        "assumptions": {
            "executor_model": "single_threaded",
            "callback_group_semantics": "mutually_exclusive",
            "environment": {"rmw": "rmw_cyclonedds_cpp"},
        },
    })
    write_yaml(root / "C" / "tasks.yaml", {
        "tasks": [{
            "id": "cb_camera",
            "topic": "/camera/image",
            "chain_ids": ["chain_a"],
            "wcet": {"C_wc_us": 3000, "sample_count": 2000},
            "confidence": "high",
        }]
    })
    write_text(root / "C" / "e2e.csv", "chain_id,deadline_ms,E2E_wc_ms,E2E_p99_ms,E2E_p50_ms\nchain_a,100,70,60,40\n")
    write_yaml(root / "C" / "timing_bounds.yaml", {
        "policy": {"minimum_sample_count": 1000, "policy_id": "default"},
        "tasks": [{"task_id": "cb_camera", "wcet_us": 3000, "bound_kind": "observed_worst", "sample_count": 2000, "confidence": "high"}],
        "chains": [{"chain_id": "chain_a", "e2e_bound_ms": 70, "bound_kind": "observed_worst"}],
    })
    write_text(root / "C" / "bounds_report.md", "# Bounds report\n")
    write_yaml(root / "D" / "arrival_model.yaml", {
        "topics": [{"name": "/camera/image", "rmw": "rmw_cyclonedds_cpp", "source": "sample_data"}]
    })
    write_text(root / "D" / "rmw_sensitivity.md", "# RMW sensitivity\n")


def test_ready_session_passes_with_acknowledged_sample_trace_warning(tmp_path, monkeypatch):
    from app.artifacts.readiness import run_readiness

    write_minimal_ready_session(tmp_path)
    patch_readiness_store(tmp_path, monkeypatch)
    result = run_readiness("session-a", acknowledgements={"uncertainty.sample_data.arrival_model.yaml"})

    assert result.overall_status == "PASS_WITH_WARNINGS"
    assert result.has_blocking_failures is False
    assert result.has_unacknowledged_warnings is False


def test_missing_verification_contract_fails(tmp_path, monkeypatch):
    from app.artifacts.readiness import run_readiness

    write_minimal_ready_session(tmp_path)
    (tmp_path / "A" / "verification_contract.yaml").unlink()
    patch_readiness_store(tmp_path, monkeypatch)

    result = run_readiness("session-a")

    assert result.overall_status == "FAIL"
    assert any(check.reason_code == "MISSING_ARTIFACT" and check.affected_artifact == "verification_contract.yaml" for check in result.checks)


def test_empirical_estimate_used_as_analytical_bound_fails(tmp_path, monkeypatch):
    from app.artifacts.readiness import run_readiness

    write_minimal_ready_session(tmp_path)
    write_yaml(tmp_path / "C" / "timing_bounds.yaml", {
        "policy": {"minimum_sample_count": 1000, "policy_id": "default"},
        "tasks": [{"task_id": "cb_camera", "wcet_us": 3000, "bound_kind": "analytical_upper_bound", "source_type": "trace", "sample_count": 2000}],
    })
    patch_readiness_store(tmp_path, monkeypatch)

    result = run_readiness("session-a")

    assert result.overall_status == "FAIL"
    assert any(check.reason_code == "EMPIRICAL_MARKED_ANALYTICAL" for check in result.checks)


def test_checklist_wrapper_preserves_legacy_shape(tmp_path, monkeypatch):
    from app.artifacts.checklist import run_checklist

    write_minimal_ready_session(tmp_path)
    patch_readiness_store(tmp_path, monkeypatch)

    items = run_checklist("session-a")

    assert all(set(item) >= {"item", "status", "detail"} for item in items)
    assert any(item["item"] == "artifact.graph.json" for item in items)
```

- [ ] **Step 2: Run readiness tests to verify they fail**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_readiness_gate.py -v
```

Expected: FAIL with `ModuleNotFoundError: No module named 'app.artifacts.readiness'`.

- [ ] **Step 3: Add readiness engine**

Create `mc4ros2/mc4ros2-web/backend/app/artifacts/readiness.py`:

```python
"""Stage E readiness gate for artifact contract consistency."""

from __future__ import annotations

import csv
from io import StringIO
from pathlib import Path
from typing import Any

from app.artifacts.io import dump_artifact, load_artifact
from app.artifacts.store import session_store
from app.models.evidence import (
    ReadinessCheck,
    ReadinessResult,
    ReadinessSeverity,
    UncertaintyFlag,
)


_REQUIRED_ARTIFACTS: list[tuple[str, str]] = [
    ("A", "graph.json"),
    ("A", "chains.yaml"),
    ("A", "qos_contract.yaml"),
    ("A", "verification_contract.yaml"),
    ("C", "tasks.yaml"),
    ("C", "e2e.csv"),
    ("C", "timing_bounds.yaml"),
    ("C", "bounds_report.md"),
    ("D", "arrival_model.yaml"),
    ("D", "rmw_sensitivity.md"),
]


def _path(session_id: str, stage: str, name: str) -> Path:
    return session_store.get_stage_dir(session_id, stage) / name


def _check(
    check_id: str,
    severity: ReadinessSeverity,
    artifact: str,
    message: str,
    reason_code: str,
    action: str,
    entity: str = "",
    flags: list[UncertaintyFlag] | None = None,
    acknowledgements: set[str] | None = None,
    details: dict[str, Any] | None = None,
) -> ReadinessCheck:
    acked = check_id in (acknowledgements or set())
    return ReadinessCheck(
        check_id=check_id,
        severity=severity,
        status=severity,
        affected_artifact=artifact,
        affected_entity=entity,
        message=message,
        reason_code=reason_code,
        recommended_action=action,
        acknowledged=acked,
        uncertainty_flags=flags or [],
        details=details or {},
    )


def _artifact_checks(session_id: str, acknowledgements: set[str]) -> list[ReadinessCheck]:
    checks: list[ReadinessCheck] = []
    for stage, name in _REQUIRED_ARTIFACTS:
        exists = _path(session_id, stage, name).exists()
        checks.append(
            _check(
                f"artifact.{name}",
                ReadinessSeverity.PASS if exists else ReadinessSeverity.FAIL,
                name,
                f"{name} is present." if exists else f"{name} is missing.",
                "ARTIFACT_PRESENT" if exists else "MISSING_ARTIFACT",
                "Generate the artifact before export.",
                acknowledgements=acknowledgements,
            )
        )
    return checks


def _csv_rows(text: str) -> list[dict[str, str]]:
    if not text:
        return []
    return list(csv.DictReader(StringIO(text)))


def _chain_checks(session_id: str, acknowledgements: set[str]) -> list[ReadinessCheck]:
    chains = load_artifact(_path(session_id, "A", "chains.yaml")).get("chains", [])
    tasks = load_artifact(_path(session_id, "C", "tasks.yaml")).get("tasks", [])
    qos_contracts = load_artifact(_path(session_id, "A", "qos_contract.yaml")).get("contracts", [])
    verification = load_artifact(_path(session_id, "A", "verification_contract.yaml"))
    arrival_topics = load_artifact(_path(session_id, "D", "arrival_model.yaml")).get("topics", [])

    task_chain_ids = {chain_id for task in tasks for chain_id in task.get("chain_ids", [])}
    qos_topics = {entry.get("topic") for entry in qos_contracts}
    property_chain_ids = {item.get("chain_id") for item in verification.get("properties", [])}
    arrival_topic_names = {item.get("name") for item in arrival_topics}

    checks: list[ReadinessCheck] = []
    for chain in chains:
        chain_id = chain.get("id", "")
        deadline = chain.get("deadline_ms")
        checks.append(
            _check(
                f"chains.deadline.{chain_id}",
                ReadinessSeverity.PASS if deadline and deadline > 0 else ReadinessSeverity.FAIL,
                "chains.yaml",
                f"Chain {chain_id} has deadline_ms={deadline}." if deadline else f"Chain {chain_id} has no deadline_ms.",
                "CHAIN_DEADLINE_PRESENT" if deadline else "MISSING_CHAIN_DEADLINE",
                "Set a positive deadline_ms for the chain.",
                entity=chain_id,
                acknowledgements=acknowledgements,
            )
        )
        checks.append(
            _check(
                f"chains.tasks.{chain_id}",
                ReadinessSeverity.PASS if chain_id in task_chain_ids else ReadinessSeverity.FAIL,
                "tasks.yaml",
                f"Chain {chain_id} has task coverage." if chain_id in task_chain_ids else f"Chain {chain_id} is not covered by tasks.yaml.",
                "CHAIN_TASKS_PRESENT" if chain_id in task_chain_ids else "MISSING_CHAIN_TASKS",
                "Regenerate tasks.yaml or add task chain_ids for this chain.",
                entity=chain_id,
                acknowledgements=acknowledgements,
            )
        )
        checks.append(
            _check(
                f"chains.properties.{chain_id}",
                ReadinessSeverity.PASS if chain_id in property_chain_ids else ReadinessSeverity.FAIL,
                "verification_contract.yaml",
                f"Chain {chain_id} has an approved property." if chain_id in property_chain_ids else f"Chain {chain_id} has no verification property.",
                "CHAIN_PROPERTY_PRESENT" if chain_id in property_chain_ids else "MISSING_CHAIN_PROPERTY",
                "Add a verification property for this chain.",
                entity=chain_id,
                acknowledgements=acknowledgements,
            )
        )
        missing_qos = [topic for topic in chain.get("topics", []) if topic not in qos_topics]
        checks.append(
            _check(
                f"chains.qos.{chain_id}",
                ReadinessSeverity.PASS if not missing_qos else ReadinessSeverity.FAIL,
                "qos_contract.yaml",
                f"All chain topics have QoS contracts." if not missing_qos else f"Missing QoS contracts for topics: {missing_qos}",
                "CHAIN_QOS_PRESENT" if not missing_qos else "MISSING_CHAIN_QOS",
                "Add QoS contract entries for every chain topic.",
                entity=chain_id,
                acknowledgements=acknowledgements,
                details={"missing_topics": missing_qos},
            )
        )
        missing_arrival = [topic for topic in chain.get("topics", []) if topic not in arrival_topic_names]
        checks.append(
            _check(
                f"chains.arrival.{chain_id}",
                ReadinessSeverity.PASS if not missing_arrival else ReadinessSeverity.FAIL,
                "arrival_model.yaml",
                f"All chain topics have arrival models." if not missing_arrival else f"Missing arrival models for topics: {missing_arrival}",
                "CHAIN_ARRIVAL_PRESENT" if not missing_arrival else "MISSING_CHAIN_ARRIVAL",
                "Add arrival_model.yaml entries for every chain topic.",
                entity=chain_id,
                acknowledgements=acknowledgements,
                details={"missing_topics": missing_arrival},
            )
        )
    return checks


def _timing_checks(session_id: str, acknowledgements: set[str]) -> list[ReadinessCheck]:
    tasks = load_artifact(_path(session_id, "C", "tasks.yaml")).get("tasks", [])
    timing_bounds = load_artifact(_path(session_id, "C", "timing_bounds.yaml"))
    bound_tasks = timing_bounds.get("tasks", [])
    minimum_samples = int((timing_bounds.get("policy") or {}).get("minimum_sample_count", 1000))
    checks: list[ReadinessCheck] = []

    for task in tasks:
        task_id = task.get("id", "")
        wcet = (task.get("wcet") or {}).get("C_wc_us", task.get("wcet_us", 0))
        checks.append(
            _check(
                f"tasks.wcet.{task_id}",
                ReadinessSeverity.PASS if wcet and wcet > 0 else ReadinessSeverity.FAIL,
                "tasks.yaml",
                f"Task {task_id} has WCET {wcet} us." if wcet and wcet > 0 else f"Task {task_id} has non-positive WCET.",
                "WCET_POSITIVE" if wcet and wcet > 0 else "NON_POSITIVE_WCET",
                "Regenerate timing evidence or set a positive reviewed WCET override.",
                entity=task_id,
                acknowledgements=acknowledgements,
            )
        )

    for bound in bound_tasks:
        task_id = bound.get("task_id") or bound.get("id", "")
        bound_kind = bound.get("bound_kind")
        sample_count = int(bound.get("sample_count", 0) or 0)
        checks.append(
            _check(
                f"bounds.kind.{task_id}",
                ReadinessSeverity.PASS if bound_kind else ReadinessSeverity.FAIL,
                "timing_bounds.yaml",
                f"Task {task_id} declares bound_kind={bound_kind}." if bound_kind else f"Task {task_id} has no bound_kind.",
                "BOUND_KIND_PRESENT" if bound_kind else "MISSING_BOUND_KIND",
                "Set bound_kind to observed_percentile, observed_worst, estimated_wcet, analytical_upper_bound, or user_override.",
                entity=task_id,
                acknowledgements=acknowledgements,
            )
        )
        if bound_kind == "analytical_upper_bound" and bound.get("source_type") in {"trace", "observed_trace", "sample_data"}:
            checks.append(
                _check(
                    f"bounds.analytical_source.{task_id}",
                    ReadinessSeverity.FAIL,
                    "timing_bounds.yaml",
                    f"Task {task_id} marks trace-derived data as analytical_upper_bound.",
                    "EMPIRICAL_MARKED_ANALYTICAL",
                    "Change bound_kind to an empirical kind or provide a real analytical derivation source.",
                    entity=task_id,
                    flags=[UncertaintyFlag.EMPIRICAL_ESTIMATE_USED_AS_BOUND],
                    acknowledgements=acknowledgements,
                )
            )
        if sample_count and sample_count < minimum_samples:
            checks.append(
                _check(
                    f"sample_count.{task_id}",
                    ReadinessSeverity.WARN,
                    "timing_bounds.yaml",
                    f"Task {task_id} has sample_count={sample_count} below minimum_sample_count={minimum_samples}.",
                    "LOW_SAMPLE_COUNT",
                    "Collect more samples or acknowledge the uncertainty before export.",
                    entity=task_id,
                    flags=[UncertaintyFlag.LOW_SAMPLE_COUNT],
                    acknowledgements=acknowledgements,
                    details={"sample_count": sample_count, "minimum_sample_count": minimum_samples},
                )
            )
    return checks


def _assumption_checks(session_id: str, acknowledgements: set[str]) -> list[ReadinessCheck]:
    qos = load_artifact(_path(session_id, "A", "qos_contract.yaml"))
    verification = load_artifact(_path(session_id, "A", "verification_contract.yaml"))
    arrival = load_artifact(_path(session_id, "D", "arrival_model.yaml"))
    graph = load_artifact(_path(session_id, "A", "graph.json"))
    checks: list[ReadinessCheck] = []

    qos_rmw = (qos.get("analysis_scope") or {}).get("rmw")
    verification_rmw = ((verification.get("assumptions") or {}).get("environment") or {}).get("rmw")
    graph_rmw = (graph.get("meta") or {}).get("rmw")
    arrival_rmws = {topic.get("rmw") for topic in arrival.get("topics", []) if topic.get("rmw")}
    rmws = {item for item in [qos_rmw, verification_rmw, graph_rmw, *arrival_rmws] if item}
    checks.append(
        _check(
            "assumptions.rmw",
            ReadinessSeverity.PASS if len(rmws) <= 1 else ReadinessSeverity.FAIL,
            "qos_contract.yaml",
            f"RMW assumptions are consistent: {sorted(rmws)}." if len(rmws) <= 1 else f"RMW assumptions conflict: {sorted(rmws)}.",
            "RMW_CONSISTENT" if len(rmws) <= 1 else "RMW_CONFLICT",
            "Resolve RMW assumptions across graph, QoS, verification, and arrival artifacts.",
            flags=[] if len(rmws) <= 1 else [UncertaintyFlag.STATIC_RUNTIME_CONFLICT],
            acknowledgements=acknowledgements,
            details={"rmws": sorted(rmws)},
        )
    )

    assumptions = verification.get("assumptions") or {}
    if assumptions.get("executor_model") in {None, "", "unknown"}:
        checks.append(
            _check(
                "assumptions.executor_model",
                ReadinessSeverity.WARN,
                "verification_contract.yaml",
                "Executor model is unknown.",
                "UNKNOWN_EXECUTOR_SEMANTICS",
                "Review and acknowledge the unknown executor assumption or select a concrete model.",
                flags=[UncertaintyFlag.UNKNOWN_EXECUTOR_SEMANTICS],
                acknowledgements=acknowledgements,
            )
        )
    if assumptions.get("callback_group_semantics") in {None, "", "unknown"}:
        checks.append(
            _check(
                "assumptions.callback_groups",
                ReadinessSeverity.WARN,
                "verification_contract.yaml",
                "Callback group semantics are unknown.",
                "UNKNOWN_CALLBACK_GROUP_SEMANTICS",
                "Review and acknowledge the unknown callback-group assumption or select concrete semantics.",
                flags=[UncertaintyFlag.UNKNOWN_CALLBACK_GROUP_SEMANTICS],
                acknowledgements=acknowledgements,
            )
        )
    return checks


def _uncertainty_checks(session_id: str, acknowledgements: set[str]) -> list[ReadinessCheck]:
    checks: list[ReadinessCheck] = []
    for stage, name in [("B", "scenario_meta.json"), ("D", "arrival_model.yaml"), ("C", "tasks.yaml")]:
        data = load_artifact(_path(session_id, stage, name))
        if not data:
            continue
        text = str(data).lower()
        if "sample_data" in text or "sample_trace" in text:
            checks.append(
                _check(
                    f"uncertainty.sample_data.{name}",
                    ReadinessSeverity.WARN,
                    name,
                    f"{name} includes sample data markers.",
                    "SAMPLE_TRACE_USED",
                    "Acknowledge sample data use before export.",
                    flags=[UncertaintyFlag.SAMPLE_TRACE],
                    acknowledgements=acknowledgements,
                )
            )
        if "partial_scenario_failure" in text:
            checks.append(
                _check(
                    f"uncertainty.partial_failure.{name}",
                    ReadinessSeverity.WARN,
                    name,
                    f"{name} includes partial scenario failure markers.",
                    "PARTIAL_SCENARIO_FAILURE",
                    "Review successful and failed scenario coverage before export.",
                    flags=[UncertaintyFlag.PARTIAL_SCENARIO_FAILURE],
                    acknowledgements=acknowledgements,
                )
            )
    return checks


def run_readiness(session_id: str, acknowledgements: set[str] | None = None) -> ReadinessResult:
    ack = acknowledgements or set()
    checks: list[ReadinessCheck] = []
    checks.extend(_artifact_checks(session_id, ack))
    checks.extend(_chain_checks(session_id, ack))
    checks.extend(_timing_checks(session_id, ack))
    checks.extend(_assumption_checks(session_id, ack))
    checks.extend(_uncertainty_checks(session_id, ack))
    return ReadinessResult.from_checks(checks)


def write_readiness_result(session_id: str, acknowledgements: set[str] | None = None) -> ReadinessResult:
    result = run_readiness(session_id, acknowledgements=acknowledgements)
    path = session_store.get_stage_dir(session_id, "export") / "readiness_result.json"
    dump_artifact(path, result.model_dump(mode="json"))
    return result
```

- [ ] **Step 4: Replace checklist with compatibility wrapper**

Replace `mc4ros2/mc4ros2-web/backend/app/artifacts/checklist.py` with:

```python
"""Compatibility wrapper over the Stage E readiness gate."""

from __future__ import annotations

from typing import Any

from app.artifacts.readiness import run_readiness


def run_checklist(session_id: str) -> list[dict[str, Any]]:
    """Return legacy checklist items from the new readiness result."""
    result = run_readiness(session_id)
    return [
        {
            "item": check.check_id,
            "status": check.status.value,
            "detail": check.message,
            "reason_code": check.reason_code,
            "affected_artifact": check.affected_artifact,
            "affected_entity": check.affected_entity,
            "recommended_action": check.recommended_action,
            "acknowledged": check.acknowledged,
            "uncertainty_flags": [flag.value for flag in check.uncertainty_flags],
        }
        for check in result.checks
    ]
```

- [ ] **Step 5: Run readiness tests**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_readiness_gate.py -v
```

Expected: PASS, 4 tests.

- [ ] **Step 6: Run old checklist tests**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_checklist.py -v
```

Expected: Some old assertions may fail because item names changed from Korean labels to stable check IDs. Update the old test assertions to check `reason_code`, `status`, and affected artifacts instead of localized item text.

- [ ] **Step 7: Commit**

```bash
git add mc4ros2/mc4ros2-web/backend/app/artifacts/readiness.py mc4ros2/mc4ros2-web/backend/app/artifacts/checklist.py mc4ros2/mc4ros2-web/backend/tests/test_readiness_gate.py mc4ros2/mc4ros2-web/backend/tests/test_checklist.py
git commit -m "feat: add stage e readiness gate"
```

## Task 5: Export Router Gating And Warning Acknowledgements

**Files:**
- Modify: `mc4ros2/mc4ros2-web/backend/app/routers/export.py`
- Test: `mc4ros2/mc4ros2-web/backend/tests/test_export_readiness_router.py`

- [ ] **Step 1: Write failing router tests**

Create `mc4ros2/mc4ros2-web/backend/tests/test_export_readiness_router.py`:

```python
"""Tests for export readiness API behavior."""

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_readiness_endpoint_returns_structured_result(monkeypatch):
    from app.models.evidence import ReadinessCheck, ReadinessResult, ReadinessSeverity
    import app.routers.export as export_router

    monkeypatch.setattr(export_router.session_store, "get_session", lambda session_id: object())
    monkeypatch.setattr(
        export_router,
        "write_readiness_result",
        lambda session_id, acknowledgements=None: ReadinessResult.from_checks([
            ReadinessCheck(
                check_id="artifact.graph.json",
                severity=ReadinessSeverity.PASS,
                status=ReadinessSeverity.PASS,
                affected_artifact="graph.json",
                message="graph.json is present.",
                reason_code="ARTIFACT_PRESENT",
                recommended_action="No action required.",
            )
        ]),
    )
    monkeypatch.setattr(export_router, "write_evidence_index", lambda session_id: None)

    response = client.get("/api/session/session-a/export/readiness")

    assert response.status_code == 200
    assert response.json()["overall_status"] == "PASS"
    assert response.json()["checks"][0]["check_id"] == "artifact.graph.json"


def test_generate_bundle_blocks_unacknowledged_warnings(monkeypatch):
    from app.models.evidence import ReadinessCheck, ReadinessResult, ReadinessSeverity
    import app.routers.export as export_router

    monkeypatch.setattr(export_router.session_store, "get_session", lambda session_id: object())
    monkeypatch.setattr(
        export_router,
        "write_readiness_result",
        lambda session_id, acknowledgements=None: ReadinessResult.from_checks([
            ReadinessCheck(
                check_id="sample_count.cb1",
                severity=ReadinessSeverity.WARN,
                status=ReadinessSeverity.WARN,
                affected_artifact="timing_bounds.yaml",
                affected_entity="cb1",
                message="Low sample count.",
                reason_code="LOW_SAMPLE_COUNT",
                recommended_action="Acknowledge or collect more samples.",
            )
        ]),
    )
    monkeypatch.setattr(export_router, "write_evidence_index", lambda session_id: None)

    response = client.post("/api/session/session-a/export")

    assert response.status_code == 400
    assert "unacknowledged warning" in response.json()["detail"].lower()
```

- [ ] **Step 2: Run router tests to verify they fail**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_export_readiness_router.py -v
```

Expected: FAIL because `/export/readiness` does not exist and export does not block unacknowledged warnings.

- [ ] **Step 3: Modify export router**

Replace `mc4ros2/mc4ros2-web/backend/app/routers/export.py` with:

```python
"""Export router: readiness validation, Stage E bundle generation, and download."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.artifacts.checklist import run_checklist
from app.artifacts.evidence import write_evidence_index
from app.artifacts.readiness import write_readiness_result
from app.artifacts.store import session_store
from app.export.bundler import create_bundle

router = APIRouter(prefix="/api/session/{session_id}/export", tags=["export"])


class AcknowledgementRequest(BaseModel):
    check_ids: list[str] = []


def _ensure_session(session_id: str) -> None:
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")


@router.get("/checklist")
async def get_checklist(session_id: str):
    _ensure_session(session_id)
    return run_checklist(session_id)


@router.get("/readiness")
async def get_readiness(session_id: str):
    _ensure_session(session_id)
    result = write_readiness_result(session_id)
    write_evidence_index(session_id)
    return result.model_dump(mode="json")


@router.post("/acknowledge")
async def acknowledge_readiness(session_id: str, request: AcknowledgementRequest):
    _ensure_session(session_id)
    result = write_readiness_result(session_id, acknowledgements=set(request.check_ids))
    write_evidence_index(session_id)
    return result.model_dump(mode="json")


@router.post("")
async def generate_bundle(session_id: str, request: AcknowledgementRequest | None = None):
    _ensure_session(session_id)
    acknowledgements = set(request.check_ids) if request else set()
    readiness = write_readiness_result(session_id, acknowledgements=acknowledgements)
    write_evidence_index(session_id)

    if readiness.has_blocking_failures:
        failures = [check.check_id for check in readiness.checks if check.status == "FAIL"]
        raise HTTPException(
            status_code=400,
            detail=f"{len(failures)} readiness failure(s): {', '.join(failures)}",
        )
    if readiness.has_unacknowledged_warnings:
        warnings = [
            check.check_id
            for check in readiness.checks
            if check.status == "WARN" and not check.acknowledged
        ]
        raise HTTPException(
            status_code=400,
            detail=f"{len(warnings)} unacknowledged warning(s): {', '.join(warnings)}",
        )

    zip_path = create_bundle(session_id)
    session_store.update_stage_status(session_id, "export", "complete")
    return {"zip_path": str(zip_path), "size_bytes": zip_path.stat().st_size}


@router.get("/download")
async def download_bundle(session_id: str):
    export_dir = session_store.get_stage_dir(session_id, "export")
    zip_path = export_dir / "stage_e_input.zip"
    if not zip_path.exists():
        raise HTTPException(status_code=404, detail="Generate bundle first")
    return FileResponse(
        path=str(zip_path),
        media_type="application/zip",
        filename=f"stage_e_input_{session_id[:8]}.zip",
    )
```

- [ ] **Step 4: Run router tests**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_export_readiness_router.py -v
```

Expected: PASS, 2 tests.

- [ ] **Step 5: Commit**

```bash
git add mc4ros2/mc4ros2-web/backend/app/routers/export.py mc4ros2/mc4ros2-web/backend/tests/test_export_readiness_router.py
git commit -m "feat: gate export on readiness"
```

## Task 6: Artifact Router Override Marking

**Files:**
- Modify: `mc4ros2/mc4ros2-web/backend/app/routers/artifacts.py`
- Test: `mc4ros2/mc4ros2-web/backend/tests/test_artifact_overrides.py`

- [ ] **Step 1: Write failing override test**

Create `mc4ros2/mc4ros2-web/backend/tests/test_artifact_overrides.py`:

```python
"""Tests for user override marker persistence on edited artifacts."""

from pathlib import Path

import yaml

from app.routers.artifacts import _mark_user_override


def test_mark_user_override_sets_metadata_on_yaml_dict():
    data = {
        "contracts": [
            {"topic": "/camera/image", "reliability": "reliable"}
        ]
    }

    marked = _mark_user_override("qos_contract.yaml", data, "test-user")

    assert marked["contracts"][0]["user_override"] is True
    assert marked["contracts"][0]["source"] == "user_override"
    assert marked["contracts"][0]["override_history"][0]["actor"] == "test-user"


def test_mark_user_override_leaves_readiness_result_unchanged():
    data = {"overall_status": "PASS", "checks": []}

    marked = _mark_user_override("readiness_result.json", data, "test-user")

    assert marked == data
```

- [ ] **Step 2: Run override test to verify it fails**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_artifact_overrides.py -v
```

Expected: FAIL with `ImportError` for `_mark_user_override`.

- [ ] **Step 3: Modify artifacts router**

In `mc4ros2/mc4ros2-web/backend/app/routers/artifacts.py`, extend `_ARTIFACT_STAGE`:

```python
_ARTIFACT_STAGE: dict[str, str] = {
    "graph.json": "A",
    "chains.yaml": "A",
    "qos_contract.yaml": "A",
    "verification_contract.yaml": "A",
    "tasks.yaml": "C",
    "e2e.csv": "C",
    "timing_bounds.yaml": "C",
    "bounds_report.md": "C",
    "arrival_model.yaml": "D",
    "rmw_sensitivity.md": "D",
    "scenario_meta.json": "B",
    "execution_graph.json": "B",
    "preflight_history.json": "B",
    "preflight_latest.json": "B",
    "readiness_result.json": "export",
    "evidence_index.json": "export",
    "pipeline_summary.md": "export",
}
```

Add these helpers below `_TEXT_TYPES`:

```python
from datetime import datetime


_EDITABLE_CONTRACT_ARTIFACTS = {
    "chains.yaml",
    "qos_contract.yaml",
    "verification_contract.yaml",
    "timing_bounds.yaml",
    "arrival_model.yaml",
}


def _override_entry(actor: str) -> dict[str, str]:
    return {
        "actor": actor,
        "timestamp": datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
        "source": "artifact_editor",
    }


def _mark_dict_override(value: dict[str, Any], actor: str) -> dict[str, Any]:
    value = dict(value)
    value["user_override"] = True
    value["source"] = "user_override"
    history = list(value.get("override_history") or [])
    history.append(_override_entry(actor))
    value["override_history"] = history
    return value


def _mark_user_override(name: str, data: Any, actor: str = "local_user") -> Any:
    if name not in _EDITABLE_CONTRACT_ARTIFACTS:
        return data
    if not isinstance(data, dict):
        return data
    marked = dict(data)
    for key in ("chains", "contracts", "properties", "tasks", "topics"):
        if isinstance(marked.get(key), list):
            marked[key] = [
                _mark_dict_override(item, actor) if isinstance(item, dict) else item
                for item in marked[key]
            ]
    if not any(isinstance(marked.get(key), list) for key in ("chains", "contracts", "properties", "tasks", "topics")):
        marked = _mark_dict_override(marked, actor)
    return marked
```

Inside `save_artifact`, after parsing JSON data, call `_mark_user_override` before writing:

```python
data: Any = json.loads(raw)
data = _mark_user_override(name, data)
```

- [ ] **Step 4: Run override tests**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_artifact_overrides.py -v
```

Expected: PASS, 2 tests.

- [ ] **Step 5: Commit**

```bash
git add mc4ros2/mc4ros2-web/backend/app/routers/artifacts.py mc4ros2/mc4ros2-web/backend/tests/test_artifact_overrides.py
git commit -m "feat: mark artifact edits as overrides"
```

## Task 7: Stage E Bundle Contents

**Files:**
- Modify: `mc4ros2/mc4ros2-web/backend/app/export/bundler.py`
- Test: `mc4ros2/mc4ros2-web/backend/tests/test_export_bundle.py`

- [ ] **Step 1: Write failing bundle test**

Create `mc4ros2/mc4ros2-web/backend/tests/test_export_bundle.py`:

```python
"""Tests for Stage E bundle contents."""

from pathlib import Path
from unittest.mock import MagicMock
import zipfile


def patch_bundler_store(tmp_path: Path, monkeypatch):
    import app.export.bundler as bundler

    store = MagicMock()
    store.get_stage_dir.side_effect = lambda session_id, stage: tmp_path / stage
    store.get_session.return_value = MagicMock(workspace_path="/tmp/ws")
    monkeypatch.setattr(bundler, "session_store", store)


def write(path: Path, text: str = "{}") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_bundle_includes_new_readiness_artifacts(tmp_path, monkeypatch):
    from app.export.bundler import create_bundle

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_bundler_store(tmp_path, monkeypatch)
    for stage, name in [
        ("A", "graph.json"),
        ("A", "chains.yaml"),
        ("A", "qos_contract.yaml"),
        ("A", "verification_contract.yaml"),
        ("C", "tasks.yaml"),
        ("C", "e2e.csv"),
        ("C", "timing_bounds.yaml"),
        ("C", "bounds_report.md"),
        ("D", "arrival_model.yaml"),
        ("D", "rmw_sensitivity.md"),
        ("export", "readiness_result.json"),
        ("export", "evidence_index.json"),
    ]:
        write(tmp_path / stage / name)

    zip_path = create_bundle("session-a")

    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())

    assert "verification_contract.yaml" in names
    assert "timing_bounds.yaml" in names
    assert "readiness_result.json" in names
    assert "evidence_index.json" in names
    assert "pipeline_summary.md" in names
```

- [ ] **Step 2: Run bundle test to verify it fails**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_export_bundle.py -v
```

Expected: FAIL because the current bundler omits `verification_contract.yaml`, `timing_bounds.yaml`, readiness result, and evidence index.

- [ ] **Step 3: Modify bundle required file list**

In `mc4ros2/mc4ros2-web/backend/app/export/bundler.py`, replace `_REQUIRED_FILES` with:

```python
_REQUIRED_FILES = [
    ("A", "graph.json"),
    ("A", "chains.yaml"),
    ("A", "qos_contract.yaml"),
    ("A", "verification_contract.yaml"),
    ("C", "tasks.yaml"),
    ("C", "e2e.csv"),
    ("C", "timing_bounds.yaml"),
    ("C", "bounds_report.md"),
    ("D", "arrival_model.yaml"),
    ("D", "rmw_sensitivity.md"),
    ("export", "readiness_result.json"),
    ("export", "evidence_index.json"),
]
```

In `generate_pipeline_summary`, add readiness counts after `e2e_status` is built:

```python
    readiness_path = session_store.get_stage_dir(session_id, "export") / "readiness_result.json"
    readiness = {}
    if readiness_path.exists():
        try:
            readiness = json.loads(readiness_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            readiness = {}
    checks = readiness.get("checks", [])
    fail_count = sum(1 for check in checks if check.get("status") == "FAIL")
    warn_count = sum(1 for check in checks if check.get("status") == "WARN")
```

Replace the `"## Stage E 준비 체크"` section with:

```python
    lines += [
        "",
        "## Stage E Readiness",
        f"- Overall status: `{readiness.get('overall_status', 'UNKNOWN')}`",
        f"- FAIL checks: {fail_count}",
        f"- WARN checks: {warn_count}",
        "",
        "| Artifact | Included |",
        "|---|---|",
    ]
```

Keep the loop over `_REQUIRED_FILES` below that section.

- [ ] **Step 4: Run bundle test**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest tests/test_export_bundle.py -v
```

Expected: PASS, 1 test.

- [ ] **Step 5: Commit**

```bash
git add mc4ros2/mc4ros2-web/backend/app/export/bundler.py mc4ros2/mc4ros2-web/backend/tests/test_export_bundle.py
git commit -m "feat: include readiness artifacts in export bundle"
```

## Task 8: Frontend Readiness Review Panel

**Files:**
- Modify: `mc4ros2/mc4ros2-web/frontend/src/types/index.ts`
- Modify: `mc4ros2/mc4ros2-web/frontend/src/api/pipeline.ts`
- Modify: `mc4ros2/mc4ros2-web/frontend/src/stages/Export/index.tsx`

- [ ] **Step 1: Add TypeScript readiness types**

Append to `mc4ros2/mc4ros2-web/frontend/src/types/index.ts`:

```ts
// ─── Stage E Readiness ───────────────────────────────────────────────────────

export type ReadinessStatus = 'PASS' | 'PASS_WITH_WARNINGS' | 'FAIL'
export type ReadinessSeverity = 'PASS' | 'WARN' | 'FAIL' | 'INFO'

export interface ReadinessCheck {
  check_id: string
  severity: ReadinessSeverity
  status: ReadinessSeverity
  affected_artifact: string
  affected_entity: string
  message: string
  reason_code: string
  recommended_action: string
  acknowledged: boolean
  uncertainty_flags: string[]
  timestamp: string
  details: Record<string, unknown>
}

export interface ReadinessResult {
  version: string
  overall_status: ReadinessStatus
  generated_at: string
  checks: ReadinessCheck[]
}
```

- [ ] **Step 2: Add readiness API calls**

In `mc4ros2/mc4ros2-web/frontend/src/api/pipeline.ts`, update the import:

```ts
import type { BoundingPolicy, CheckItem, DistributionData, ReadinessResult } from '../types'
```

Replace `Export` with:

```ts
export const Export = {
  checklist: (id: string) =>
    api.get<CheckItem[]>(`${base(id)}/export/checklist`).then((r) => r.data),

  readiness: (id: string) =>
    api.get<ReadinessResult>(`${base(id)}/export/readiness`).then((r) => r.data),

  acknowledge: (id: string, checkIds: string[]) =>
    api.post<ReadinessResult>(`${base(id)}/export/acknowledge`, { check_ids: checkIds }).then((r) => r.data),

  generate: (id: string, checkIds: string[] = []) =>
    api.post(`${base(id)}/export`, { check_ids: checkIds }).then((r) => r.data),

  downloadUrl: (id: string) => `/api${base(id)}/export/download`,
}
```

- [ ] **Step 3: Replace ExportPanel with readiness-first UI**

Replace `mc4ros2/mc4ros2-web/frontend/src/stages/Export/index.tsx` with:

```tsx
import { useState, useCallback, useEffect } from 'react'
import { Export as ExportApi } from '../../api/pipeline'
import { useSessionStore } from '../../store/sessionStore'
import type { ReadinessCheck, ReadinessResult, ReadinessSeverity } from '../../types'

function statusStyles(status: ReadinessSeverity | 'PASS_WITH_WARNINGS') {
  switch (status) {
    case 'PASS':
      return 'border-green-200 bg-green-50 text-green-800'
    case 'WARN':
    case 'PASS_WITH_WARNINGS':
      return 'border-yellow-200 bg-yellow-50 text-yellow-800'
    case 'FAIL':
      return 'border-red-200 bg-red-50 text-red-800'
    case 'INFO':
      return 'border-slate-200 bg-slate-50 text-slate-700'
  }
}

function canExport(readiness: ReadinessResult | null) {
  if (!readiness) return false
  const hasFail = readiness.checks.some((check) => check.status === 'FAIL')
  const hasUnackedWarn = readiness.checks.some((check) => check.status === 'WARN' && !check.acknowledged)
  return !hasFail && !hasUnackedWarn
}

function CheckRow({
  check,
  selected,
  onToggle,
}: {
  check: ReadinessCheck
  selected: boolean
  onToggle: (id: string) => void
}) {
  const canAcknowledge = check.status === 'WARN' && !check.acknowledged
  return (
    <div className={`border px-4 py-3 ${statusStyles(check.status)}`}>
      <div className="flex items-start gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2">
            <span className="text-xs font-mono font-semibold">{check.status}</span>
            <span className="text-sm font-medium text-slate-900">{check.check_id}</span>
            {check.acknowledged && <span className="text-xs text-yellow-700">acknowledged</span>}
          </div>
          <div className="mt-1 text-sm text-slate-700">{check.message}</div>
          <div className="mt-1 text-xs text-slate-500">
            {check.affected_artifact}
            {check.affected_entity ? ` / ${check.affected_entity}` : ''}
          </div>
          {check.uncertainty_flags.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1">
              {check.uncertainty_flags.map((flag) => (
                <span key={flag} className="border border-yellow-300 bg-white px-2 py-0.5 text-xs text-yellow-800">
                  {flag}
                </span>
              ))}
            </div>
          )}
          <div className="mt-2 text-xs text-slate-600">{check.recommended_action}</div>
        </div>
        {canAcknowledge && (
          <label className="flex shrink-0 items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={selected}
              onChange={() => onToggle(check.check_id)}
              className="h-4 w-4"
            />
            acknowledge
          </label>
        )}
      </div>
    </div>
  )
}

export function ExportPanel() {
  const { activeSession } = useSessionStore()
  const sessionId = activeSession?.session_id ?? null

  const [readiness, setReadiness] = useState<ReadinessResult | null>(null)
  const [selectedWarnings, setSelectedWarnings] = useState<Set<string>>(new Set())
  const [bundleReady, setBundleReady] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const failCount = readiness?.checks.filter((check) => check.status === 'FAIL').length ?? 0
  const warnCount = readiness?.checks.filter((check) => check.status === 'WARN').length ?? 0
  const unackedWarnCount = readiness?.checks.filter((check) => check.status === 'WARN' && !check.acknowledged).length ?? 0

  const refreshReadiness = useCallback(async () => {
    if (!sessionId) return
    setBusy(true)
    setError(null)
    try {
      const result = await ExportApi.readiness(sessionId)
      setReadiness(result)
      setSelectedWarnings(new Set())
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Readiness check failed')
    } finally {
      setBusy(false)
    }
  }, [sessionId])

  const toggleWarning = useCallback((checkId: string) => {
    setSelectedWarnings((current) => {
      const next = new Set(current)
      if (next.has(checkId)) next.delete(checkId)
      else next.add(checkId)
      return next
    })
  }, [])

  const acknowledgeSelected = useCallback(async () => {
    if (!sessionId) return
    setBusy(true)
    setError(null)
    try {
      const result = await ExportApi.acknowledge(sessionId, Array.from(selectedWarnings))
      setReadiness(result)
      setSelectedWarnings(new Set())
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Acknowledgement failed')
    } finally {
      setBusy(false)
    }
  }, [sessionId, selectedWarnings])

  const generateBundle = useCallback(async () => {
    if (!sessionId) return
    setBusy(true)
    setError(null)
    try {
      await ExportApi.generate(sessionId, Array.from(selectedWarnings))
      setBundleReady(true)
      await refreshReadiness()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Bundle generation failed')
    } finally {
      setBusy(false)
    }
  }, [sessionId, selectedWarnings, refreshReadiness])

  const downloadBundle = useCallback(() => {
    if (!sessionId) return
    window.open(ExportApi.downloadUrl(sessionId), '_blank')
  }, [sessionId])

  useEffect(() => {
    if (sessionId) refreshReadiness()
  }, [sessionId, refreshReadiness])

  return (
    <div className="flex h-full flex-col gap-4">
      <div className="flex shrink-0 items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold text-slate-800">Stage E Readiness</h2>
          <p className="text-xs text-slate-500">Evidence package gate for UPPAAL/TChecker handoff</p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={refreshReadiness}
            disabled={busy || !sessionId}
            className="border border-slate-300 px-3 py-1.5 text-xs hover:bg-slate-50 disabled:opacity-50"
          >
            {busy ? 'Checking...' : 'Run Check'}
          </button>
          <button
            onClick={acknowledgeSelected}
            disabled={busy || selectedWarnings.size === 0}
            className="border border-yellow-300 bg-yellow-50 px-3 py-1.5 text-xs text-yellow-800 hover:bg-yellow-100 disabled:opacity-50"
          >
            Acknowledge Selected
          </button>
          <button
            onClick={generateBundle}
            disabled={busy || !canExport(readiness)}
            className="bg-green-700 px-4 py-1.5 text-sm text-white hover:bg-green-800 disabled:opacity-50"
          >
            Generate ZIP
          </button>
          {bundleReady && (
            <button
              onClick={downloadBundle}
              className="bg-blue-700 px-4 py-1.5 text-sm text-white hover:bg-blue-800"
            >
              Download
            </button>
          )}
        </div>
      </div>

      {error && <div className="shrink-0 border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{error}</div>}

      {readiness && (
        <div className="grid shrink-0 grid-cols-4 gap-3">
          <div className={`border p-3 ${statusStyles(readiness.overall_status)}`}>
            <div className="text-xs uppercase tracking-wide">Overall</div>
            <div className="text-lg font-semibold">{readiness.overall_status}</div>
          </div>
          <div className="border border-red-200 bg-red-50 p-3 text-red-800">
            <div className="text-xs uppercase tracking-wide">Fail</div>
            <div className="text-lg font-semibold">{failCount}</div>
          </div>
          <div className="border border-yellow-200 bg-yellow-50 p-3 text-yellow-800">
            <div className="text-xs uppercase tracking-wide">Warn</div>
            <div className="text-lg font-semibold">{warnCount}</div>
          </div>
          <div className="border border-slate-200 bg-white p-3 text-slate-800">
            <div className="text-xs uppercase tracking-wide">Unacknowledged</div>
            <div className="text-lg font-semibold">{unackedWarnCount}</div>
          </div>
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-auto space-y-2">
        {!readiness && !busy && (
          <div className="flex h-40 items-center justify-center border border-dashed border-slate-300 text-sm text-slate-400">
            Select a session to run readiness checks
          </div>
        )}
        {readiness?.checks.map((check) => (
          <CheckRow
            key={check.check_id}
            check={check}
            selected={selectedWarnings.has(check.check_id)}
            onToggle={toggleWarning}
          />
        ))}
      </div>
    </div>
  )
}
```

- [ ] **Step 4: Run frontend build**

Run:

```bash
cd mc4ros2/mc4ros2-web/frontend
npm run build
```

Expected: PASS with Vite production build output.

- [ ] **Step 5: Commit**

```bash
git add mc4ros2/mc4ros2-web/frontend/src/types/index.ts mc4ros2/mc4ros2-web/frontend/src/api/pipeline.ts mc4ros2/mc4ros2-web/frontend/src/stages/Export/index.tsx
git commit -m "feat: show readiness review before export"
```

## Task 9: Full Backend Regression And Docs Linkage

**Files:**
- Modify: `mc4ros2/mc4ros2-web/USER_MANUAL_KO.md`
- Modify: `mc4ros2/docs/MC4ROS2_Pipeline_Requirements.md`

- [ ] **Step 1: Add user-facing readiness documentation**

Append to `mc4ros2/mc4ros2-web/USER_MANUAL_KO.md`:

```markdown
## Stage E Readiness Gate

Stage E export는 단순 ZIP 생성이 아니라 evidence package 발행 단계입니다.
Export 화면은 `readiness_result.json`과 `evidence_index.json`을 생성하고 다음 상태를 표시합니다.

- `PASS`: export 가능한 상태입니다.
- `PASS_WITH_WARNINGS`: FAIL은 없지만 사용자가 확인해야 할 uncertainty가 있습니다.
- `FAIL`: Stage E 입력으로 사용할 수 없어 export가 차단됩니다.

WARN 항목은 sample trace, 낮은 sample count, unknown executor semantics, manual override 같은 불확실성을 의미합니다.
사용자가 WARN을 acknowledge하면 그 사실은 `readiness_result.json`에 기록되고 export bundle에 포함됩니다.
FAIL 항목은 artifact 누락, chain deadline 누락, QoS/arrival/property 누락, 0 이하 WCET, RMW 충돌, empirical 값을 analytical upper bound로 잘못 표시한 경우처럼 bundle 신뢰성을 깨는 상태입니다.
```

- [ ] **Step 2: Add requirements implementation note**

Append to `mc4ros2/docs/MC4ROS2_Pipeline_Requirements.md`:

```markdown
## MVP Readiness Implementation Note

The current MVP implements the Stage E evidence package gate around `readiness_result.json` and `evidence_index.json`.
The gate covers artifact presence, approved chain coverage, QoS coverage, verification properties, arrival models, positive WCET values, bound kind separation, RMW consistency, low sample-count warnings, sample trace warnings, and manual override provenance.

Live trace execution, complete RMW sensitivity comparison, and full response-time analysis remain extension points.
The MVP accepts imported or sample evidence as long as provenance and uncertainty are explicit and WARN conditions are acknowledged before export.
```

- [ ] **Step 3: Run backend tests**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest
```

Expected: PASS. If existing unrelated tests fail because they assert the old checklist item labels, update those assertions to use stable `reason_code` values and rerun.

- [ ] **Step 4: Run frontend build**

Run:

```bash
cd mc4ros2/mc4ros2-web/frontend
npm run build
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add mc4ros2/mc4ros2-web/USER_MANUAL_KO.md mc4ros2/docs/MC4ROS2_Pipeline_Requirements.md
git commit -m "docs: document stage e readiness gate"
```

## Task 10: End-To-End Manual Verification

**Files:**
- No code files unless a verification defect is found.

- [ ] **Step 1: Start backend**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Expected: server starts and logs `Uvicorn running on http://0.0.0.0:8000`.

- [ ] **Step 2: Start frontend**

Run in another terminal:

```bash
cd mc4ros2/mc4ros2-web/frontend
npm run dev
```

Expected: Vite prints a local URL, usually `http://localhost:5173/`.

- [ ] **Step 3: Create or select a session**

In the browser, create a session from the existing session UI. Expected: sidebar shows an active session ID and the Export panel auto-runs readiness.

- [ ] **Step 4: Seed minimal artifacts for a local smoke test**

Use the artifact editor or direct session files to create the minimal artifact set shown in the "Artifact Contract Used By This Plan" section plus `tasks.yaml`, `e2e.csv`, `arrival_model.yaml`, `bounds_report.md`, and `rmw_sensitivity.md`.

Expected: Export panel shows FAIL for missing fields until all required artifacts exist.

- [ ] **Step 5: Verify warning acknowledgement**

Set `arrival_model.yaml` source to `sample_data`, rerun readiness, select the sample-data WARN, and click `Acknowledge Selected`.

Expected: the WARN row shows `acknowledged`, the unacknowledged count becomes 0, and `Generate ZIP` becomes enabled if there are no FAIL rows.

- [ ] **Step 6: Generate and download bundle**

Click `Generate ZIP`, then `Download`.

Expected: `stage_e_input.zip` downloads and contains:

```text
graph.json
chains.yaml
qos_contract.yaml
verification_contract.yaml
tasks.yaml
e2e.csv
timing_bounds.yaml
bounds_report.md
arrival_model.yaml
rmw_sensitivity.md
pipeline_summary.md
readiness_result.json
evidence_index.json
```

- [ ] **Step 7: Final verification commands**

Run:

```bash
cd mc4ros2/mc4ros2-web/backend
pytest
cd ../frontend
npm run build
```

Expected: both commands pass.

- [ ] **Step 8: Commit any verification fixes**

If manual verification required fixes, commit them:

```bash
git add mc4ros2/mc4ros2-web/backend mc4ros2/mc4ros2-web/frontend mc4ros2/mc4ros2-web/USER_MANUAL_KO.md mc4ros2/docs/MC4ROS2_Pipeline_Requirements.md
git commit -m "fix: polish readiness export flow"
```

If no fixes were required, do not create an empty commit.

## Self-Review

Spec coverage:
- FR-001 through FR-008 are represented through existing Stage A plus the new artifact contracts for `graph.json`, `chains.yaml`, `qos_contract.yaml`, and `verification_contract.yaml`. This MVP plan does not rewrite static/runtime discovery internals.
- FR-009 and FR-010 live trace scenario execution are deferred; MVP uses imported/sample scenario evidence as allowed by the requirements.
- FR-011 through FR-013 are covered at the artifact gate by `tasks.yaml`, `e2e.csv`, `timing_bounds.yaml`, `bounds_report.md`, bound-kind separation, policy fields, and stale/low-sample warnings. Full response-time analysis is deferred.
- FR-014 and FR-015 are covered as artifact interfaces and readiness checks for `arrival_model.yaml` and `rmw_sensitivity.md`; full calibration execution and RMW comparison are deferred.
- FR-016 is partially covered by extending the artifact router and UI; richer field-level artifact editor UX remains a later frontend plan.
- FR-017, FR-018, FR-019, and FR-020 are directly implemented by the readiness engine, evidence index, uncertainty warnings, acknowledgement flow, and gated ZIP bundler.
- Session persistence continues to use the existing session store, with new export artifacts written into the session `export` directory.

Placeholder scan:
- No task uses placeholder markers from the writing-plans skill.
- Deferred systems are explicitly out of MVP scope and named as future plans, not left as ambiguous steps.

Type consistency:
- Backend readiness statuses use `PASS`, `PASS_WITH_WARNINGS`, and `FAIL` for overall status.
- Backend check status/severity use `PASS`, `WARN`, `FAIL`, and `INFO`.
- Frontend `ReadinessResult` and `ReadinessCheck` mirror the Pydantic models.
- API payload uses `check_ids` consistently for acknowledgement and export generation.
