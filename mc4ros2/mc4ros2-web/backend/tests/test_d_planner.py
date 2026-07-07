"""Tests for Stage D planner (sweep matrix, arrival model)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.models.stage_d import SweepDimension
from app.stages.d_planner import build_experiments, preview_sweep, _synthetic_experiment_result


class TestBuildExperiments:
    def test_cartesian_product(self):
        sweep = SweepDimension(
            rmw_list=["rmw_fastrtps_cpp", "rmw_cyclonedds_cpp"],
            msg_types=["Array1k", "Array4k"],
            rates_hz=[10, 20],
            reliabilities=["reliable"],
            max_runtime_sec=30,
        )
        experiments = build_experiments(sweep)
        # 2 RMW × 2 msg × 2 rates × 1 reliability = 8
        assert len(experiments) == 8

    def test_single_combination(self):
        sweep = SweepDimension(
            rmw_list=["rmw_fastrtps_cpp"],
            msg_types=["Array4k"],
            rates_hz=[20],
            reliabilities=["reliable"],
            max_runtime_sec=60,
        )
        experiments = build_experiments(sweep)
        assert len(experiments) == 1
        exp = experiments[0]
        assert exp["rmw"] == "rmw_fastrtps_cpp"
        assert exp["msg_type"] == "Array4k"
        assert exp["rate"] == 20
        assert exp["reliability"] == "reliable"
        assert exp["duration_sec"] == 60

    def test_msg_type_to_bytes_mapping(self):
        sweep = SweepDimension(
            rmw_list=["rmw_fastrtps_cpp"],
            msg_types=["Array4k"],
            rates_hz=[20],
            reliabilities=["reliable"],
            max_runtime_sec=60,
        )
        experiments = build_experiments(sweep)
        assert experiments[0]["msg_size"] == 4096  # Array4k = 4096 bytes


class TestPreviewSweep:
    def test_total_combinations_matches(self):
        sweep = SweepDimension(
            rmw_list=["rmw_a", "rmw_b"],
            msg_types=["Array4k"],
            rates_hz=[10, 20, 50],
            reliabilities=["reliable", "best_effort"],
            max_runtime_sec=60,
        )
        preview = preview_sweep(sweep)
        assert preview.total_combinations == 12  # 2 × 1 × 3 × 2
        assert preview.estimated_minutes > 0

    def test_dimensions_included(self):
        sweep = SweepDimension(
            rmw_list=["rmw_cyclonedds_cpp"],
            msg_types=["Array1k", "Array4k"],
            rates_hz=[20],
            reliabilities=["reliable"],
            max_runtime_sec=30,
        )
        preview = preview_sweep(sweep)
        assert "msg_types" in preview.dimensions
        assert "rmw_list" in preview.dimensions


class TestSyntheticResult:
    def test_returns_required_keys(self):
        exp = {
            "msg_type": "Array4k", "msg_size": 4096,
            "rate": 20, "reliability": "reliable",
            "rmw": "rmw_cyclonedds_cpp",
            "duration_sec": 60, "warmup_sec": 5,
        }
        result = _synthetic_experiment_result(exp)
        assert "latency_min_us" in result
        assert "latency_max_us" in result
        assert "latency_mean_us" in result
        assert "latency_p99_us" in result
        assert result["latency_min_us"] > 0
        assert result["latency_max_us"] > result["latency_min_us"]

    def test_deterministic(self):
        exp = {
            "msg_type": "Array4k", "msg_size": 4096,
            "rate": 20, "reliability": "reliable",
            "rmw": "rmw_fastrtps_cpp",
            "duration_sec": 60, "warmup_sec": 5,
        }
        r1 = _synthetic_experiment_result(exp)
        r2 = _synthetic_experiment_result(exp)
        assert r1["latency_mean_us"] == pytest.approx(r2["latency_mean_us"])
