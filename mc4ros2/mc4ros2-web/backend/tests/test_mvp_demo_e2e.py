from io import BytesIO
import zipfile

import httpx
import pytest
import pytest_asyncio

from app.main import app


@pytest_asyncio.fixture
async def client(tmp_path, monkeypatch):
    from app.artifacts.store import SessionStore
    import app.artifacts.evidence as evidence
    import app.artifacts.readiness as readiness
    import app.export.bundler as bundler
    import app.routers.export as export_router
    import app.routers.sessions as sessions_router

    test_store = SessionStore(tmp_path / "sessions")
    monkeypatch.setattr(sessions_router, "session_store", test_store)
    monkeypatch.setattr(export_router, "session_store", test_store)
    monkeypatch.setattr(readiness, "session_store", test_store)
    monkeypatch.setattr(evidence, "session_store", test_store)
    monkeypatch.setattr(bundler, "session_store", test_store)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as test_client:
        yield test_client


@pytest.mark.asyncio
async def test_demo_seed_readiness_acknowledge_export_flow(client):
    create_response = await client.post("/api/session", json={"name": "demo-e2e"})
    assert create_response.status_code == 201
    session_id = create_response.json()["session_id"]

    seed_response = await client.post(f"/api/session/{session_id}/export/demo-seed")
    assert seed_response.status_code == 200
    assert seed_response.json()["status"] == "seeded"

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
        assert all(
            check["acknowledged"]
            for check in ack_response.json()["checks"]
            if check["check_id"] in warning_ids
        )

    export_response = await client.post(f"/api/session/{session_id}/export")
    assert export_response.status_code == 200
    export_payload = export_response.json()
    assert export_payload["zip_path"].endswith("stage_e_input.zip")
    assert export_payload["size_bytes"] > 0

    download_response = await client.get(f"/api/session/{session_id}/export/download")
    assert download_response.status_code == 200
    assert "application/zip" in download_response.headers["content-type"]
    content_disposition = download_response.headers["content-disposition"]
    assert "attachment" in content_disposition
    assert f'stage_e_input_{session_id[:8]}.zip' in content_disposition
    if "content-length" in download_response.headers:
        assert int(download_response.headers["content-length"]) == len(
            download_response.content
        )

    with zipfile.ZipFile(BytesIO(download_response.content)) as bundle:
        bundle_names = set(bundle.namelist())

    assert {
        "readiness_result.json",
        "evidence_index.json",
        "pipeline_summary.md",
    }.issubset(bundle_names)


@pytest.mark.asyncio
async def test_download_missing_session_returns_404(client):
    response = await client.get("/api/session/not-a-session/export/download")

    assert response.status_code == 404
    assert response.json()["detail"] == "Session not found"
