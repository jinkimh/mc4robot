"""Tests for evidence_index.json generation."""

import json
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


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def test_evidence_index_records_stage_artifact_fields(tmp_path, monkeypatch):
    from app.artifacts.evidence import build_evidence_index

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_evidence_store(tmp_path, monkeypatch)
    write_yaml(
        tmp_path / "A" / "qos_contract.yaml",
        {
            "contracts": [
                {"topic": "/camera/image", "source": "runtime_cli", "confidence": "high"}
            ]
        },
    )

    index = build_evidence_index("session-a")

    records = [r for r in index.records if r.artifact_path == "A/qos_contract.yaml"]
    assert any(r.pointer == "/contracts/0/topic" for r in records)
    assert any(r.source_type == SourceType.RUNTIME_CLI for r in records)


def test_evidence_index_marks_user_override_uncertainty(tmp_path, monkeypatch):
    from app.artifacts.evidence import build_evidence_index

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_evidence_store(tmp_path, monkeypatch)
    write_yaml(
        tmp_path / "C" / "timing_bounds.yaml",
        {
            "tasks": [
                {
                    "task_id": "cb_camera",
                    "wcet_us": 3000,
                    "bound_kind": "user_override",
                    "source": "user_override",
                    "confidence": "medium",
                }
            ]
        },
    )

    index = build_evidence_index("session-a")

    task_records = [r for r in index.records if r.pointer.startswith("/tasks/0")]
    assert any(r.source_type == SourceType.USER_OVERRIDE for r in task_records)
    assert any(UncertaintyFlag.MANUAL_OVERRIDE in r.uncertainty_flags for r in task_records)


def test_scalar_records_inherit_parent_provenance(tmp_path, monkeypatch):
    from app.artifacts.evidence import build_evidence_index

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_evidence_store(tmp_path, monkeypatch)
    write_yaml(
        tmp_path / "A" / "qos_contract.yaml",
        {
            "contracts": [
                {
                    "topic": "/camera/image",
                    "source": "runtime_cli",
                    "source_reference": "ros2 topic info -v /camera/image",
                    "command": "ros2 topic info -v /camera/image",
                    "exit_status": 0,
                    "tool_version": "ros2 humble",
                    "parser_version": "static-v1",
                    "confidence": "high",
                    "uncertainty_flags": ["missing_runtime_data"],
                }
            ]
        },
    )

    index = build_evidence_index("session-a")
    topic_record = next(
        r
        for r in index.records
        if r.artifact_path == "A/qos_contract.yaml" and r.pointer == "/contracts/0/topic"
    )

    assert topic_record.source_type == SourceType.RUNTIME_CLI
    assert topic_record.source_reference == "ros2 topic info -v /camera/image"
    assert topic_record.generated_command == "ros2 topic info -v /camera/image"
    assert topic_record.exit_status == 0
    assert topic_record.tool_version == "ros2 humble"
    assert topic_record.parser_version == "static-v1"
    assert topic_record.confidence == "high"
    assert UncertaintyFlag.MISSING_RUNTIME_DATA in topic_record.uncertainty_flags


def test_child_source_override_does_not_keep_parent_command_metadata(tmp_path, monkeypatch):
    from app.artifacts.evidence import build_evidence_index

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_evidence_store(tmp_path, monkeypatch)
    write_yaml(
        tmp_path / "A" / "qos_contract.yaml",
        {
            "source": "runtime_cli",
            "source_reference": "ros2 topic info -v /camera/image",
            "command": "ros2 topic info -v /camera/image",
            "exit_status": 0,
            "tool_version": "ros2 humble",
            "parser_version": "runtime-v1",
            "confidence": "high",
            "contracts": [
                {
                    "topic": "/camera/image",
                    "source": "user_override",
                    "depth": 10,
                }
            ],
        },
    )

    index = build_evidence_index("session-a")
    topic_record = next(
        r
        for r in index.records
        if r.artifact_path == "A/qos_contract.yaml" and r.pointer == "/contracts/0/topic"
    )

    assert topic_record.source_type == SourceType.USER_OVERRIDE
    assert topic_record.source_reference == ""
    assert topic_record.generated_command is None
    assert topic_record.exit_status is None
    assert topic_record.tool_version is None
    assert topic_record.parser_version is None
    assert topic_record.confidence == "unknown"
    assert UncertaintyFlag.MANUAL_OVERRIDE in topic_record.uncertainty_flags


def test_explicit_unknown_source_resets_parent_metadata(tmp_path, monkeypatch):
    from app.artifacts.evidence import build_evidence_index

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_evidence_store(tmp_path, monkeypatch)
    write_yaml(
        tmp_path / "A" / "qos_contract.yaml",
        {
            "source": "runtime_cli",
            "source_reference": "ros2 topic info -v /camera/image",
            "command": "ros2 topic info -v /camera/image",
            "confidence": "high",
            "uncertainty_flags": ["missing_runtime_data"],
            "contracts": [{"topic": "/camera/image", "source": "unknown"}],
        },
    )

    index = build_evidence_index("session-a")
    topic_record = next(
        r
        for r in index.records
        if r.artifact_path == "A/qos_contract.yaml" and r.pointer == "/contracts/0/topic"
    )

    assert topic_record.source_type == SourceType.UNKNOWN
    assert topic_record.source_reference == ""
    assert topic_record.generated_command is None
    assert topic_record.confidence == "unknown"
    assert UncertaintyFlag.MISSING_RUNTIME_DATA not in topic_record.uncertainty_flags


def test_child_source_override_uses_only_child_uncertainty_flags(tmp_path, monkeypatch):
    from app.artifacts.evidence import build_evidence_index

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_evidence_store(tmp_path, monkeypatch)
    write_yaml(
        tmp_path / "A" / "qos_contract.yaml",
        {
            "source": "runtime_cli",
            "uncertainty_flags": ["missing_runtime_data"],
            "contracts": [
                {
                    "topic": "/camera/image",
                    "source": "sample_data",
                    "uncertainty_flags": ["sample_trace"],
                }
            ],
        },
    )

    index = build_evidence_index("session-a")
    topic_record = next(
        r
        for r in index.records
        if r.artifact_path == "A/qos_contract.yaml" and r.pointer == "/contracts/0/topic"
    )

    assert UncertaintyFlag.SAMPLE_TRACE in topic_record.uncertainty_flags
    assert UncertaintyFlag.MISSING_RUNTIME_DATA not in topic_record.uncertainty_flags


def test_explicit_unknown_source_resets_unknown_parent_metadata(tmp_path, monkeypatch):
    from app.artifacts.evidence import build_evidence_index

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_evidence_store(tmp_path, monkeypatch)
    write_yaml(
        tmp_path / "A" / "qos_contract.yaml",
        {
            "source_reference": "parent-ref",
            "command": "parent-cmd",
            "confidence": "high",
            "uncertainty_flags": ["missing_runtime_data"],
            "contracts": [{"topic": "/camera/image", "source": "unknown"}],
        },
    )

    index = build_evidence_index("session-a")
    topic_record = next(
        r
        for r in index.records
        if r.artifact_path == "A/qos_contract.yaml" and r.pointer == "/contracts/0/topic"
    )

    assert topic_record.source_type == SourceType.UNKNOWN
    assert topic_record.source_reference == ""
    assert topic_record.generated_command is None
    assert topic_record.confidence == "unknown"
    assert UncertaintyFlag.MISSING_RUNTIME_DATA not in topic_record.uncertainty_flags


def test_evidence_index_records_nested_scenario_meta(tmp_path, monkeypatch):
    from app.artifacts.evidence import build_evidence_index

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_evidence_store(tmp_path, monkeypatch)
    write_json(
        tmp_path / "B" / "normal" / "scenario_meta.json",
        {
            "scenario_id": "normal",
            "source": "sample_data",
            "trace_dir": "/tmp/trace-normal",
        },
    )

    index = build_evidence_index("session-a")

    records = [
        r
        for r in index.records
        if r.artifact_path == "B/normal/scenario_meta.json"
    ]
    assert any(r.pointer == "/scenario_id" for r in records)
    assert any(UncertaintyFlag.SAMPLE_TRACE in r.uncertainty_flags for r in records)
