"""Tests for Stage E bundle contents."""

from collections import Counter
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
        names = zf.namelist()
    counts = Counter(names)

    assert counts["pipeline_summary.md"] == 1
    assert not [name for name, count in counts.items() if count > 1]
    assert "verification_contract.yaml" in names
    assert "timing_bounds.yaml" in names
    assert "readiness_result.json" in names
    assert "evidence_index.json" in names
    assert "pipeline_summary.md" in names


def test_bundle_summary_tolerates_malformed_readiness_json(tmp_path, monkeypatch):
    from app.export.bundler import create_bundle

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_bundler_store(tmp_path, monkeypatch)
    write(tmp_path / "export" / "readiness_result.json", "[]")
    write(tmp_path / "export" / "evidence_index.json")

    zip_path = create_bundle("session-a")

    with zipfile.ZipFile(zip_path) as zf:
        summary = zf.read("pipeline_summary.md").decode("utf-8")

    assert "Overall status: `UNKNOWN`" in summary


def test_bundle_summary_counts_only_dict_readiness_checks(tmp_path, monkeypatch):
    from app.export.bundler import create_bundle

    for stage in ["A", "B", "C", "D", "export"]:
        (tmp_path / stage).mkdir()
    patch_bundler_store(tmp_path, monkeypatch)
    write(
        tmp_path / "export" / "readiness_result.json",
        '{"overall_status":"FAIL","checks":["bad", {"status":"WARN"}, {"status":"FAIL"}]}',
    )
    write(tmp_path / "export" / "evidence_index.json")

    zip_path = create_bundle("session-a")

    with zipfile.ZipFile(zip_path) as zf:
        summary = zf.read("pipeline_summary.md").decode("utf-8")

    assert "Overall status: `FAIL`" in summary
    assert "FAIL checks: 1" in summary
    assert "WARN checks: 1" in summary
