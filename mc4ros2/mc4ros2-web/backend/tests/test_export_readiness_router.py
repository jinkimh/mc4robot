"""Tests for export readiness API behavior."""

import httpx
import pytest
import pytest_asyncio

from app.main import app


@pytest_asyncio.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
    ) as test_client:
        yield test_client


@pytest.mark.asyncio
async def test_readiness_endpoint_returns_structured_result(client, monkeypatch):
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

    response = await client.get("/api/session/session-a/export/readiness")

    assert response.status_code == 200
    assert response.json()["overall_status"] == "PASS"
    assert response.json()["checks"][0]["check_id"] == "artifact.graph.json"


@pytest.mark.asyncio
async def test_generate_bundle_blocks_unacknowledged_warnings(client, monkeypatch):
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

    response = await client.post("/api/session/session-a/export")

    assert response.status_code == 400
    assert "unacknowledged warning" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_acknowledgement_persists_for_later_readiness_get(client, monkeypatch, tmp_path):
    from app.models.evidence import ReadinessCheck, ReadinessResult, ReadinessSeverity
    import app.routers.export as export_router

    warning_id = "uncertainty.sample_data.tasks.yaml"

    store = type("Store", (), {})()
    store.get_session = lambda session_id: object()
    store.get_stage_dir = lambda session_id, stage: tmp_path / session_id / stage
    monkeypatch.setattr(export_router, "session_store", store)

    def fake_readiness(session_id, acknowledgements=None):
        return ReadinessResult.from_checks([
            ReadinessCheck(
                check_id=warning_id,
                severity=ReadinessSeverity.WARN,
                status=ReadinessSeverity.WARN,
                affected_artifact="tasks.yaml",
                message="Sample data.",
                reason_code="SAMPLE_TRACE_USED",
                recommended_action="Acknowledge or replace evidence.",
                acknowledged=warning_id in set(acknowledgements or []),
            )
        ])

    monkeypatch.setattr(export_router, "write_readiness_result", fake_readiness)
    monkeypatch.setattr(export_router, "write_evidence_index", lambda session_id: None)

    ack_response = await client.post(
        "/api/session/session-a/export/acknowledge",
        json={"check_ids": [warning_id]},
    )
    get_response = await client.get("/api/session/session-a/export/readiness")

    assert ack_response.status_code == 200
    assert ack_response.json()["checks"][0]["acknowledged"] is True
    assert get_response.status_code == 200
    assert get_response.json()["checks"][0]["acknowledged"] is True
