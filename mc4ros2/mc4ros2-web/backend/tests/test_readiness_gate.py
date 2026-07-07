"""Tests for Stage E readiness gate behavior."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import yaml


def patch_readiness_store(tmp_path: Path, monkeypatch) -> None:
    import app.artifacts.readiness as readiness

    store = MagicMock()
    store.get_stage_dir.side_effect = lambda session_id, stage: tmp_path / stage
    monkeypatch.setattr(readiness, "session_store", store)


def patch_checklist_store(tmp_path: Path, monkeypatch) -> None:
    import app.artifacts.checklist as checklist
    import app.artifacts.readiness as readiness

    store = MagicMock()
    store.get_stage_dir.side_effect = lambda session_id, stage: tmp_path / stage
    monkeypatch.setattr(readiness, "session_store", store)
    if hasattr(checklist, "session_store"):
        monkeypatch.setattr(checklist, "session_store", store)


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def write_yaml(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(data, sort_keys=False), encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_required_ready_artifacts(root: Path) -> None:
    write_json(
        root / "A" / "graph.json",
        {
            "nodes": [],
            "topics": [{"name": "/camera/image"}],
            "meta": {"rmw": "rmw_cyclonedds_cpp"},
        },
    )
    write_yaml(
        root / "A" / "chains.yaml",
        {
            "chains": [
                {
                    "id": "chain_a",
                    "deadline_ms": 100,
                    "topics": ["/camera/image"],
                    "nodes": ["/camera_node"],
                }
            ]
        },
    )
    write_yaml(
        root / "A" / "qos_contract.yaml",
        {
            "analysis_scope": {"rmw": "rmw_cyclonedds_cpp"},
            "contracts": [{"topic": "/camera/image", "reliability": "reliable"}],
        },
    )
    write_yaml(
        root / "A" / "verification_contract.yaml",
        {
            "properties": [{"id": "prop_chain_a", "chain_id": "chain_a"}],
            "assumptions": {
                "executor_model": "single_threaded",
                "callback_group_semantics": "mutually_exclusive",
                "environment": {"rmw": "rmw_cyclonedds_cpp"},
            },
        },
    )
    write_yaml(
        root / "C" / "tasks.yaml",
        {
            "tasks": [
                {
                    "id": "cb_camera",
                    "chain_ids": ["chain_a"],
                    "wcet": {"C_wc_us": 3000},
                }
            ]
        },
    )
    (root / "C" / "e2e.csv").write_text("chain_id,e2e_ms\nchain_a,76\n", encoding="utf-8")
    write_yaml(
        root / "C" / "timing_bounds.yaml",
        {
            "policy": {"minimum_sample_count": 1000},
            "tasks": [
                {
                    "task_id": "cb_camera",
                    "wcet_us": 3000,
                    "bound_kind": "observed_worst",
                    "sample_count": 1500,
                }
            ],
        },
    )
    (root / "C" / "bounds_report.md").write_text("# Bounds\n", encoding="utf-8")
    write_yaml(
        root / "D" / "arrival_model.yaml",
        {
            "source": "sample_data",
            "topics": [{"name": "/camera/image", "rmw": "rmw_cyclonedds_cpp"}],
        },
    )
    (root / "D" / "rmw_sensitivity.md").write_text("# RMW\n", encoding="utf-8")


def checks_by_id(result):
    return {check.check_id: check for check in result.checks}


def test_empty_required_artifacts_fail_shape_validation(tmp_path, monkeypatch):
    from app.artifacts.readiness import run_readiness

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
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
    ]:
        path = tmp_path / stage / name
        if name.endswith(".json"):
            write_text(path, "{}")
        elif name.endswith(".yaml"):
            write_yaml(path, {})
        else:
            write_text(path, "")
    patch_readiness_store(tmp_path, monkeypatch)

    result = run_readiness("session-a")

    assert result.overall_status == "FAIL"
    assert any(check.reason_code == "INVALID_ARTIFACT_SHAPE" for check in result.checks)


def test_malformed_nested_mappings_return_failures_instead_of_crashing(tmp_path, monkeypatch):
    from app.artifacts.readiness import run_readiness

    write_required_ready_artifacts(tmp_path)
    write_text(
        tmp_path / "A" / "graph.json",
        '{"nodes": [], "topics": [], "services": [], "meta": "bad"}',
    )
    write_yaml(
        tmp_path / "A" / "qos_contract.yaml",
        {
            "analysis_scope": "bad",
            "contracts": [{"topic": "/camera/image"}],
        },
    )
    write_yaml(
        tmp_path / "A" / "verification_contract.yaml",
        {
            "approved": True,
            "properties": [{"id": "prop_a", "chain_id": "chain_a", "type": "deadline"}],
            "assumptions": "bad",
        },
    )
    write_yaml(
        tmp_path / "C" / "timing_bounds.yaml",
        {
            "policy": "bad",
            "tasks": [
                {
                    "task_id": "cb_camera",
                    "wcet_us": 3000,
                    "bound_kind": "observed_worst",
                    "sample_count": 2000,
                }
            ],
        },
    )
    patch_readiness_store(tmp_path, monkeypatch)

    result = run_readiness("session-a")

    assert result.overall_status == "FAIL"
    assert any(check.reason_code == "INVALID_ARTIFACT_SHAPE" for check in result.checks)


def test_malformed_json_artifact_returns_shape_failure(tmp_path, monkeypatch):
    from app.artifacts.readiness import run_readiness

    write_required_ready_artifacts(tmp_path)
    write_text(tmp_path / "A" / "graph.json", "{bad json")
    patch_readiness_store(tmp_path, monkeypatch)

    result = run_readiness("session-a")

    assert result.overall_status == "FAIL"
    assert any(
        check.reason_code == "INVALID_ARTIFACT_SHAPE"
        and check.affected_artifact == "graph.json"
        for check in result.checks
    )


def test_malformed_yaml_artifact_returns_shape_failure(tmp_path, monkeypatch):
    from app.artifacts.readiness import run_readiness

    write_required_ready_artifacts(tmp_path)
    write_text(tmp_path / "A" / "chains.yaml", "chains: [")
    patch_readiness_store(tmp_path, monkeypatch)

    result = run_readiness("session-a")

    assert result.overall_status == "FAIL"
    assert any(
        check.reason_code == "INVALID_ARTIFACT_SHAPE"
        and check.affected_artifact == "chains.yaml"
        for check in result.checks
    )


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


def test_minimal_ready_session_with_acknowledged_sample_data_warning_passes(tmp_session_dir, monkeypatch):
    from app.artifacts.readiness import run_readiness

    write_required_ready_artifacts(tmp_session_dir)
    patch_readiness_store(tmp_session_dir, monkeypatch)

    result = run_readiness(
        "session-a",
        acknowledgements={
            "provenance.arrival_model",
            "uncertainty.sample_data.arrival_model.yaml",
        },
    )

    checks = checks_by_id(result)
    assert result.overall_status == "PASS_WITH_WARNINGS"
    assert result.has_blocking_failures is False
    assert result.has_unacknowledged_warnings is False
    assert checks["uncertainty.sample_data.arrival_model.yaml"].status == "WARN"
    assert checks["uncertainty.sample_data.arrival_model.yaml"].acknowledged is True


def test_nested_scenario_meta_uncertainty_is_reported(tmp_session_dir, monkeypatch):
    from app.artifacts.readiness import run_readiness
    from app.models.evidence import UncertaintyFlag

    write_required_ready_artifacts(tmp_session_dir)
    write_json(
        tmp_session_dir / "B" / "normal" / "scenario_meta.json",
        {
            "scenario_id": "normal",
            "source": "sample_data",
            "status": "partial_scenario_failure",
        },
    )
    patch_readiness_store(tmp_session_dir, monkeypatch)

    result = run_readiness(
        "session-a",
        acknowledgements={
            "provenance.arrival_model",
            "uncertainty.sample_data.arrival_model.yaml",
            "uncertainty.sample_data.scenario_meta/normal.json",
            "uncertainty.partial_failure.scenario_meta/normal.json",
        },
    )
    checks = checks_by_id(result)

    sample_check = checks["uncertainty.sample_data.scenario_meta/normal.json"]
    partial_check = checks["uncertainty.partial_failure.scenario_meta/normal.json"]
    assert sample_check.status.value == "WARN"
    assert sample_check.acknowledged is True
    assert UncertaintyFlag.SAMPLE_TRACE in sample_check.uncertainty_flags
    assert partial_check.status.value == "WARN"
    assert partial_check.acknowledged is True
    assert UncertaintyFlag.PARTIAL_SCENARIO_FAILURE in partial_check.uncertainty_flags
    assert result.has_unacknowledged_warnings is False


def test_missing_verification_contract_fails_with_missing_artifact(tmp_session_dir, monkeypatch):
    from app.artifacts.readiness import run_readiness

    write_required_ready_artifacts(tmp_session_dir)
    (tmp_session_dir / "A" / "verification_contract.yaml").unlink()
    patch_readiness_store(tmp_session_dir, monkeypatch)

    result = run_readiness("session-a")

    check = checks_by_id(result)["artifact.verification_contract.yaml"]
    assert result.overall_status == "FAIL"
    assert check.status == "FAIL"
    assert check.reason_code == "MISSING_ARTIFACT"
    assert check.affected_artifact == "verification_contract.yaml"


def test_empirical_trace_derived_analytical_upper_bound_fails(tmp_session_dir, monkeypatch):
    from app.artifacts.readiness import run_readiness
    from app.models.evidence import UncertaintyFlag

    write_required_ready_artifacts(tmp_session_dir)
    write_yaml(
        tmp_session_dir / "C" / "timing_bounds.yaml",
        {
            "policy": {"minimum_sample_count": 1000},
            "tasks": [
                {
                    "task_id": "cb_camera",
                    "wcet_us": 3000,
                    "bound_kind": "analytical_upper_bound",
                    "source_type": "trace",
                    "sample_count": 1500,
                }
            ],
        },
    )
    patch_readiness_store(tmp_session_dir, monkeypatch)

    result = run_readiness("session-a")

    check = checks_by_id(result)["timing.bound_source.cb_camera"]
    assert check.status == "FAIL"
    assert check.reason_code == "EMPIRICAL_MARKED_ANALYTICAL"
    assert UncertaintyFlag.EMPIRICAL_ESTIMATE_USED_AS_BOUND in check.uncertainty_flags


def test_observed_source_as_analytical_bound_fails(tmp_session_dir, monkeypatch):
    from app.artifacts.readiness import run_readiness

    write_required_ready_artifacts(tmp_session_dir)
    write_yaml(
        tmp_session_dir / "C" / "timing_bounds.yaml",
        {
            "policy": {"minimum_sample_count": 1000, "policy_id": "default"},
            "tasks": [
                {
                    "task_id": "cb_camera",
                    "wcet_us": 3000,
                    "bound_kind": "analytical_upper_bound",
                    "source_type": "observed",
                    "sample_count": 2000,
                }
            ],
        },
    )
    patch_readiness_store(tmp_session_dir, monkeypatch)

    result = run_readiness("session-a")

    assert result.overall_status == "FAIL"
    assert any(check.reason_code == "EMPIRICAL_MARKED_ANALYTICAL" for check in result.checks)


def test_sample_derived_source_as_analytical_bound_fails(tmp_session_dir, monkeypatch):
    from app.artifacts.readiness import run_readiness

    write_required_ready_artifacts(tmp_session_dir)
    write_yaml(
        tmp_session_dir / "C" / "timing_bounds.yaml",
        {
            "policy": {"minimum_sample_count": 1000, "policy_id": "default"},
            "tasks": [
                {
                    "task_id": "cb_camera",
                    "wcet_us": 3000,
                    "bound_kind": "analytical_upper_bound",
                    "source_type": "sample-derived",
                    "sample_count": 2000,
                }
            ],
        },
    )
    patch_readiness_store(tmp_session_dir, monkeypatch)

    result = run_readiness("session-a")

    assert result.overall_status == "FAIL"
    assert any(check.reason_code == "EMPIRICAL_MARKED_ANALYTICAL" for check in result.checks)


def test_acknowledgements_do_not_apply_to_fail_or_pass_checks(tmp_session_dir, monkeypatch):
    from app.artifacts.readiness import run_readiness

    write_required_ready_artifacts(tmp_session_dir)
    (tmp_session_dir / "A" / "verification_contract.yaml").unlink()
    patch_readiness_store(tmp_session_dir, monkeypatch)

    result = run_readiness(
        "session-a",
        acknowledgements={
            "artifact.verification_contract.yaml",
            "artifact.graph.json",
        },
    )
    checks = checks_by_id(result)

    assert checks["artifact.verification_contract.yaml"].status.value == "FAIL"
    assert checks["artifact.verification_contract.yaml"].acknowledged is False
    assert checks["artifact.graph.json"].status.value == "PASS"
    assert checks["artifact.graph.json"].acknowledged is False


def test_checklist_wrapper_preserves_legacy_shape(tmp_session_dir, monkeypatch):
    from app.artifacts.checklist import run_checklist

    write_required_ready_artifacts(tmp_session_dir)
    patch_checklist_store(tmp_session_dir, monkeypatch)

    items = run_checklist("session-a")

    assert items
    assert all({"item", "status", "detail"} <= set(item) for item in items)
    assert any(item["item"] == "artifact.graph.json" for item in items)
