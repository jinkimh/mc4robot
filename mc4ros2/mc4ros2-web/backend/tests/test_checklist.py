"""Tests for Stage E compatibility checklist."""

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.artifacts.checklist import run_checklist


def make_task(task_id: str, c_wc: float = 3000.0, confidence: str = "high", sample_count: int = 2000) -> dict:
    """Build a TaskDef-compatible dict."""
    return {
        "id": task_id,
        "name": f"{task_id}_callback",
        "node": "/det",
        "callback_type": "subscription",
        "topic": "/camera/image",
        "trigger": {"type": "timer", "period_ms": 33},
        "wcet": {"C_wc_us": c_wc, "C_p99_us": c_wc * 0.9, "C_p50_us": c_wc * 0.7, "sample_count": sample_count},
        "jitter": {"J_wc_us": 100.0, "source": "inter_arrival_deviation"},
        "blocking": {"B_wc_us": 50.0, "source": "estimate"},
        "chain_ids": ["chain_a"],
        "confidence": confidence,
        "sample_count": sample_count,
    }


def write_tasks_yaml(stage_dir: Path, tasks: list[dict]) -> None:
    (stage_dir / "tasks.yaml").write_text(
        yaml.dump({"version": "1.0", "tasks": tasks}, allow_unicode=True)
    )


def write_arrival_yaml(stage_dir: Path, topics: list[dict]) -> None:
    (stage_dir / "arrival_model.yaml").write_text(
        yaml.dump({"version": "1.0", "topics": topics}, allow_unicode=True)
    )


def write_qos_yaml(stage_dir: Path, contracts: list[dict]) -> None:
    (stage_dir / "qos_contract.yaml").write_text(
        yaml.dump({"version": "1.0", "contracts": contracts}, allow_unicode=True)
    )


def write_chains_yaml(stage_dir: Path, chains: list[dict]) -> None:
    (stage_dir / "chains.yaml").write_text(
        yaml.dump({"chains": chains}, allow_unicode=True)
    )


def write_timing_bounds_yaml(stage_dir: Path, tasks: list[dict], minimum_sample_count: int = 1000) -> None:
    (stage_dir / "timing_bounds.yaml").write_text(
        yaml.dump(
            {
                "version": "1.0",
                "policy": {"minimum_sample_count": minimum_sample_count},
                "tasks": tasks,
            },
            allow_unicode=True,
        )
    )


def patch_store(tmp_path, monkeypatch):
    from unittest.mock import MagicMock
    store_mock = MagicMock()
    store_mock.get_session.return_value = MagicMock()
    store_mock.get_stage_dir.side_effect = lambda sid, stage: tmp_path / stage
    import app.artifacts.readiness as readiness
    monkeypatch.setattr(readiness, "session_store", store_mock)


class TestChecklist:
    def test_pass_when_all_present(self, tmp_path, monkeypatch):
        """All required artifacts present with valid data → PASS."""
        for stage in ["A", "B", "C", "D", "export"]:
            (tmp_path / stage).mkdir()
        patch_store(tmp_path, monkeypatch)

        write_tasks_yaml(tmp_path / "C", [make_task("cb1")])
        write_arrival_yaml(tmp_path / "D", [
            {"name": "/camera/image", "arrival": {"T_min_us": 33000, "nominal_rate_hz": 30, "T_max_us": 40000},
             "burst": {"window_ms": 100, "max_messages": 2}, "drop": {"drop_rate_at_2x_load": 0.0}},
        ])
        write_qos_yaml(tmp_path / "A", [
            {"topic": "/camera/image", "reliability": "reliable", "deadline_ms": 33}
        ])
        write_chains_yaml(tmp_path / "A", [
            {"id": "chain_a", "name": "camera_chain", "priority": "high",
             "deadline_ms": 100, "nodes": ["/det"], "topics": ["/camera/image"],
             "trigger": {"type": "timer", "period_ms": 33}}
        ])

        items = run_checklist("test-session")
        statuses = {i["item"]: i["status"] for i in items}
        assert statuses.get("artifact.tasks.yaml") == "PASS"
        assert statuses.get("timing.wcet.cb1") == "PASS"
        assert statuses.get("artifact.arrival_model.yaml") == "PASS"

    def test_fail_when_tasks_missing(self, tmp_path, monkeypatch):
        """Missing tasks.yaml → FAIL."""
        for stage in ["A", "B", "C", "D", "export"]:
            (tmp_path / stage).mkdir()
        patch_store(tmp_path, monkeypatch)

        items = run_checklist("test-session")
        statuses = {i["item"]: i["status"] for i in items}
        assert statuses.get("artifact.tasks.yaml") == "FAIL"

    def test_warn_low_sample_count(self, tmp_path, monkeypatch):
        """confidence=low tasks → WARN on sample count."""
        for stage in ["A", "B", "C", "D", "export"]:
            (tmp_path / stage).mkdir()
        patch_store(tmp_path, monkeypatch)

        write_tasks_yaml(tmp_path / "C", [
            make_task("cb1", c_wc=3000.0, confidence="low", sample_count=50)
        ])
        write_timing_bounds_yaml(tmp_path / "C", [
            {
                "task_id": "cb1",
                "wcet_us": 3000,
                "bound_kind": "observed_worst",
                "sample_count": 50,
            }
        ])

        items = run_checklist("test-session")
        statuses = {i["item"]: i["status"] for i in items}
        # tasks.yaml exists
        assert statuses.get("artifact.tasks.yaml") == "PASS"
        # sample count should warn
        sample_item = next((i for i in items if i["item"] == "timing.sample_count.cb1"), None)
        assert sample_item is not None
        assert sample_item["status"] == "WARN"
        assert sample_item["reason_code"] == "LOW_SAMPLE_COUNT"

    def test_fail_zero_c_wc(self, tmp_path, monkeypatch):
        """C_wc = 0 should FAIL."""
        for stage in ["A", "B", "C", "D", "export"]:
            (tmp_path / stage).mkdir()
        patch_store(tmp_path, monkeypatch)

        write_tasks_yaml(tmp_path / "C", [
            make_task("cb1", c_wc=0.0)  # zero C_wc!
        ])

        items = run_checklist("test-session")
        statuses = {i["item"]: i["status"] for i in items}
        assert statuses.get("timing.wcet.cb1") == "FAIL"
