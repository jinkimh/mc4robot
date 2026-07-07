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


def test_yaml_path_join_escapes_pointer_characters():
    assert yaml_path_join("contracts", "a/b", "a~b") == "/contracts/a~1b/a~0b"
