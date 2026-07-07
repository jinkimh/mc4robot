"""Tests for evidence, uncertainty, and readiness models."""

from app.models.evidence import (
    EvidenceIndex,
    EvidenceRecord,
    ReadinessCheck,
    ReadinessResult,
    ReadinessSeverity,
    SourceType,
    UncertaintyFlag,
)


def test_readiness_result_fails_if_any_fail_check():
    result = ReadinessResult.from_checks([
        ReadinessCheck(
            check_id="chains.deadline.chain_a",
            severity=ReadinessSeverity.FAIL,
            status=ReadinessSeverity.FAIL,
            affected_artifact="chains.yaml",
            affected_entity="chain_a",
            message="Chain chain_a has no deadline_ms.",
            reason_code="MISSING_CHAIN_DEADLINE",
            recommended_action="Set deadline_ms in chains.yaml.",
        )
    ])

    assert result.overall_status == "FAIL"
    assert result.has_blocking_failures is True
    assert result.has_unacknowledged_warnings is False


def test_readiness_result_requires_warning_acknowledgement():
    result = ReadinessResult.from_checks([
        ReadinessCheck(
            check_id="sample_count.cb1",
            severity=ReadinessSeverity.WARN,
            status=ReadinessSeverity.WARN,
            affected_artifact="tasks.yaml",
            affected_entity="cb1",
            message="Task cb1 has low sample count.",
            reason_code="LOW_SAMPLE_COUNT",
            recommended_action="Collect more samples or acknowledge this warning.",
            uncertainty_flags=[UncertaintyFlag.LOW_SAMPLE_COUNT],
        )
    ])

    assert result.overall_status == "PASS_WITH_WARNINGS"
    assert result.has_blocking_failures is False
    assert result.has_unacknowledged_warnings is True


def test_acknowledged_warning_does_not_block_export():
    result = ReadinessResult.from_checks([
        ReadinessCheck(
            check_id="uncertainty.sample_trace",
            severity=ReadinessSeverity.WARN,
            status=ReadinessSeverity.WARN,
            affected_artifact="scenario_meta.json",
            affected_entity="sample_trace",
            message="Sample trace data is being used.",
            reason_code="SAMPLE_TRACE_USED",
            recommended_action="Acknowledge sample trace use before export.",
            acknowledged=True,
            uncertainty_flags=[UncertaintyFlag.SAMPLE_TRACE],
        )
    ])

    assert result.overall_status == "PASS_WITH_WARNINGS"
    assert result.has_unacknowledged_warnings is False


def test_evidence_index_serializes_records():
    record = EvidenceRecord(
        artifact_path="A/graph.json",
        pointer="/nodes/0/id",
        value_summary="/camera_node",
        source_type=SourceType.STATIC_SOURCE,
        source_reference="src/camera.cpp:12",
        confidence="medium",
        uncertainty_flags=[UncertaintyFlag.MISSING_RUNTIME_DATA],
    )
    index = EvidenceIndex(records=[record])

    dumped = index.model_dump(mode="json")

    assert dumped["records"][0]["source_type"] == "static_source"
    assert dumped["records"][0]["uncertainty_flags"] == ["missing_runtime_data"]
