from app.models.context import PreflightCheckStatus, PreflightRequest, PreflightStatus
from app.services.toolchain_probe import ProbeResult, ProbeStatus


def test_preflight_fails_when_real_evidence_toolchain_missing(monkeypatch):
    import app.services.context_preflight as preflight

    ctx = type(
        "Ctx",
        (),
        {
            "ros_domain_id": 0,
            "rmw_implementation": None,
            "ros_setup": "/opt/ros/humble/setup.bash",
            "extra_setups": [],
            "overlay_setup": None,
        },
    )()

    saved = {}

    monkeypatch.setattr(preflight.context_store, "get_context", lambda context_id: ctx)
    monkeypatch.setattr(preflight.context_store, "set_status", lambda *args, **kwargs: None)
    monkeypatch.setattr(preflight.context_store, "save_preflight", lambda context_id, result: saved.setdefault("result", result))
    monkeypatch.setattr(
        preflight,
        "probe_real_evidence_toolchain",
        lambda: [ProbeResult("tracetools_analysis", ProbeStatus.FAIL, "tracetools_analysis is not importable")],
    )

    result = preflight.run_context_preflight(
        "ctx-a",
        PreflightRequest(check_ros2_cli=False, check_lttng=False, check_tracing=False, check_graph=False),
    )

    assert result.status == PreflightStatus.INVALID
    assert result.checks["toolchain.tracetools_analysis"] == PreflightCheckStatus.FAIL
    assert "tracetools_analysis is not importable" in result.messages
