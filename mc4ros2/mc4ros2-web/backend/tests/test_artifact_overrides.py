"""Tests for user override marker persistence on edited artifacts."""

import json

import httpx
import pytest
import yaml

from app.main import app
from app.routers.artifacts import _mark_user_override


async def put_artifact(session_id: str, name: str, content: bytes, content_type: str):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.put(
            f"/api/session/{session_id}/artifacts/{name}",
            content=content,
            headers={"content-type": content_type},
        )


def test_mark_user_override_sets_metadata_on_yaml_dict():
    data = {"contracts": [{"topic": "/camera/image", "reliability": "reliable"}]}

    marked = _mark_user_override("qos_contract.yaml", data, "test-user")

    assert marked["contracts"][0]["user_override"] is True
    assert marked["contracts"][0]["source"] == "user_override"
    assert marked["contracts"][0]["override_history"][0]["actor"] == "test-user"


def test_mark_user_override_leaves_readiness_result_unchanged():
    data = {"overall_status": "PASS", "checks": []}

    marked = _mark_user_override("readiness_result.json", data, "test-user")

    assert marked == data


@pytest.mark.asyncio
async def test_put_artifact_marks_json_body_for_editable_yaml(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.routers.artifacts.session_store.get_stage_dir",
        lambda session_id, stage: tmp_path / stage,
    )
    response = await put_artifact(
        "session-1",
        "verification_contract.yaml",
        json.dumps(
            {"properties": [{"id": "prop_deadline", "type": "deadline"}]}
        ).encode("utf-8"),
        "application/json",
    )

    assert response.status_code == 200
    written = yaml.safe_load((tmp_path / "A" / "verification_contract.yaml").read_text())
    assert written["properties"][0]["user_override"] is True
    assert written["properties"][0]["source"] == "user_override"
    assert written["properties"][0]["override_history"][0]["actor"] == "local_user"


@pytest.mark.asyncio
async def test_put_artifact_plain_text_remains_verbatim(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.routers.artifacts.session_store.get_stage_dir",
        lambda session_id, stage: tmp_path / stage,
    )
    body = b"# Summary\n\nPASS, no override metadata.\n"
    response = await put_artifact(
        "session-1", "pipeline_summary.md", body, "text/markdown"
    )

    assert response.status_code == 200
    assert (tmp_path / "export" / "pipeline_summary.md").read_bytes() == body


@pytest.mark.asyncio
async def test_put_artifact_does_not_mark_readiness_result(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.routers.artifacts.session_store.get_stage_dir",
        lambda session_id, stage: tmp_path / stage,
    )
    data = {"overall_status": "PASS", "checks": []}
    response = await put_artifact(
        "session-1",
        "readiness_result.json",
        json.dumps(data).encode("utf-8"),
        "application/json",
    )

    assert response.status_code == 200
    written = json.loads((tmp_path / "export" / "readiness_result.json").read_text())
    assert written == data


@pytest.mark.asyncio
async def test_put_artifact_rejects_malformed_json(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.routers.artifacts.session_store.get_stage_dir",
        lambda session_id, stage: tmp_path / stage,
    )
    response = await put_artifact(
        "session-1",
        "verification_contract.yaml",
        b'{"properties": [',
        "application/json",
    )

    assert response.status_code == 400
    assert "JSON" in response.json()["detail"]


@pytest.mark.asyncio
async def test_put_artifact_rejects_invalid_utf8_plain_text(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.routers.artifacts.session_store.get_stage_dir",
        lambda session_id, stage: tmp_path / stage,
    )
    response = await put_artifact(
        "session-1", "pipeline_summary.md", b"\xff\xfe\xfd", "text/markdown"
    )

    assert response.status_code == 400
    assert "UTF-8" in response.json()["detail"]


@pytest.mark.asyncio
async def test_put_artifact_rejects_invalid_utf8_json(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.routers.artifacts.session_store.get_stage_dir",
        lambda session_id, stage: tmp_path / stage,
    )
    response = await put_artifact(
        "session-1", "readiness_result.json", b"\xff\xfe\xfd", "application/json"
    )

    assert response.status_code == 400
    assert "JSON" in response.json()["detail"]
