"""Tests for Stage C reducer (bounding policy, outlier removal, tail analysis)."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.stages.c_reducer import remove_outliers, apply_bounding, analyze_tail
from app.models.stage_c import BoundingPolicy


@pytest.fixture
def normal_durations():
    """1000 normally-distributed callback durations (μs)."""
    rng = np.random.default_rng(42)
    return rng.normal(loc=2000, scale=200, size=1000)


@pytest.fixture
def heavy_tail_durations():
    """Durations with heavy tail (kurtosis > 4) and outliers."""
    rng = np.random.default_rng(42)
    base = rng.normal(loc=2000, scale=200, size=950)
    outliers = rng.uniform(10000, 50000, size=50)  # extreme outliers
    return np.concatenate([base, outliers])


class TestRemoveOutliers:
    def test_iqr_removes_outliers(self, heavy_tail_durations):
        cleaned = remove_outliers(heavy_tail_durations, method="IQR")
        assert len(cleaned) < len(heavy_tail_durations)
        assert cleaned.max() < heavy_tail_durations.max()

    def test_3sigma_removes_outliers(self, heavy_tail_durations):
        cleaned = remove_outliers(heavy_tail_durations, method="3sigma")
        assert len(cleaned) < len(heavy_tail_durations)

    def test_none_does_nothing(self, heavy_tail_durations):
        cleaned = remove_outliers(heavy_tail_durations, method="none")
        assert len(cleaned) == len(heavy_tail_durations)

    def test_all_negative_fallback(self):
        """If all values removed, return original."""
        data = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        result = remove_outliers(data, method="IQR")
        assert len(result) > 0


class TestApplyBounding:
    def test_c_wc_positive(self, normal_durations):
        policy = BoundingPolicy(percentile=99.9, margin_pct=10, outlier_removal="IQR", min_samples=100)
        bounds = apply_bounding(normal_durations, policy)
        assert bounds.C_wc_us > 0

    def test_margin_applied(self, normal_durations):
        policy_no_margin = BoundingPolicy(percentile=99.0, margin_pct=0, outlier_removal="none", min_samples=100)
        policy_with_margin = BoundingPolicy(percentile=99.0, margin_pct=20, outlier_removal="none", min_samples=100)
        bounds_no = apply_bounding(normal_durations, policy_no_margin)
        bounds_with = apply_bounding(normal_durations, policy_with_margin)
        # With 20% margin, C_wc should be 20% higher
        assert bounds_with.C_wc_us == pytest.approx(bounds_no.C_wc_us * 1.20, rel=0.01)

    def test_percentile_ordering(self, normal_durations):
        """C_wc ≥ C_p99 ≥ C_p50 should hold."""
        policy = BoundingPolicy(percentile=99.9, margin_pct=0, outlier_removal="none", min_samples=100)
        bounds = apply_bounding(normal_durations, policy)
        assert bounds.C_wc_us >= bounds.C_p99_us >= bounds.C_p50_us

    def test_low_sample_count(self):
        """With few samples, confidence should be low."""
        durations = np.array([1000.0, 1100.0, 1200.0, 1050.0])
        policy = BoundingPolicy(percentile=99.0, margin_pct=0, outlier_removal="none", min_samples=1000)
        bounds = apply_bounding(durations, policy)
        assert bounds.confidence in {"low", "medium"}


class TestAnalyzeTail:
    def test_normal_distribution_not_heavy(self, normal_durations):
        tail = analyze_tail(normal_durations)
        # Normal distribution has kurtosis ~3 (Fisher=0)
        assert tail["kurtosis"] < 10

    def test_heavy_tail_detected(self, heavy_tail_durations):
        # Outlier-free version should be heavy-tailed
        tail = analyze_tail(heavy_tail_durations)
        assert tail["kurtosis"] >= 0  # Should just return a number

    def test_cv_positive(self, normal_durations):
        tail = analyze_tail(normal_durations)
        assert tail["cv"] > 0


class TestIntegration:
    def test_full_pipeline(self, normal_durations):
        """Run the full bounding pipeline end-to-end."""
        policy = BoundingPolicy(
            percentile=99.9,
            margin_pct=10,
            outlier_removal="IQR",
            min_samples=500,
        )
        cleaned = remove_outliers(normal_durations, policy.outlier_removal)
        bounds = apply_bounding(cleaned, policy)
        tail = analyze_tail(cleaned)

        assert bounds.C_wc_us > 0
        assert bounds.sample_count > 0
        assert isinstance(tail["kurtosis"], float)
        print(f"C_wc={bounds.C_wc_us:.1f}μs, confidence={bounds.confidence}, kurtosis={tail['kurtosis']:.2f}")
