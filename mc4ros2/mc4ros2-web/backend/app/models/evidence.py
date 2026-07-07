"""Evidence, uncertainty, and Stage E readiness data models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


class SourceType(str, Enum):
    STATIC_SOURCE = "static_source"
    RUNTIME_CLI = "runtime_cli"
    TRACE = "trace"
    PERFORMANCE_TEST = "performance_test"
    USER_OVERRIDE = "user_override"
    SAMPLE_DATA = "sample_data"
    DERIVED = "derived"
    UNKNOWN = "unknown"


class UncertaintyFlag(str, Enum):
    LOW_SAMPLE_COUNT = "low_sample_count"
    MISSING_RUNTIME_DATA = "missing_runtime_data"
    STATIC_RUNTIME_CONFLICT = "static_runtime_conflict"
    TRACE_COVERAGE_GAP = "trace_coverage_gap"
    MOCKED_INPUT = "mocked_input"
    SAMPLE_TRACE = "sample_trace"
    HEAVY_TAIL_DISTRIBUTION = "heavy_tail_distribution"
    ESTIMATED_BLOCKING = "estimated_blocking"
    UNKNOWN_EXECUTOR_SEMANTICS = "unknown_executor_semantics"
    UNKNOWN_CALLBACK_GROUP_SEMANTICS = "unknown_callback_group_semantics"
    EMPIRICAL_ESTIMATE_USED_AS_BOUND = "empirical_estimate_used_as_bound"
    ACCELERATOR_DEPENDENCY_UNMODELED = "accelerator_dependency_unmodeled"
    DERIVED_QOS_DEFAULT = "derived_qos_default"
    MANUAL_OVERRIDE = "manual_override"
    PARTIAL_SCENARIO_FAILURE = "partial_scenario_failure"


class ReadinessSeverity(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    WARN = "WARN"
    INFO = "INFO"


class EvidenceRecord(BaseModel):
    artifact_path: str
    pointer: str
    value_summary: str
    source_type: SourceType = SourceType.UNKNOWN
    source_reference: str = ""
    generated_command: str | None = None
    exit_status: int | None = None
    tool_version: str | None = None
    parser_version: str | None = None
    confidence: str = "unknown"
    uncertainty_flags: list[UncertaintyFlag] = Field(default_factory=list)
    generated_at: str = Field(default_factory=utc_now_iso)


class EvidenceIndex(BaseModel):
    version: str = "1.0"
    generated_at: str = Field(default_factory=utc_now_iso)
    records: list[EvidenceRecord] = Field(default_factory=list)


class ReadinessCheck(BaseModel):
    check_id: str
    severity: ReadinessSeverity
    status: ReadinessSeverity
    affected_artifact: str
    affected_entity: str = ""
    message: str
    reason_code: str
    recommended_action: str
    acknowledged: bool = False
    uncertainty_flags: list[UncertaintyFlag] = Field(default_factory=list)
    timestamp: str = Field(default_factory=utc_now_iso)
    details: dict[str, Any] = Field(default_factory=dict)


class ReadinessResult(BaseModel):
    version: str = "1.0"
    overall_status: str
    generated_at: str = Field(default_factory=utc_now_iso)
    checks: list[ReadinessCheck] = Field(default_factory=list)

    @property
    def has_blocking_failures(self) -> bool:
        return any(check.status == ReadinessSeverity.FAIL for check in self.checks)

    @property
    def has_unacknowledged_warnings(self) -> bool:
        return any(
            check.status == ReadinessSeverity.WARN and not check.acknowledged
            for check in self.checks
        )

    @classmethod
    def from_checks(cls, checks: list[ReadinessCheck]) -> "ReadinessResult":
        if any(check.status == ReadinessSeverity.FAIL for check in checks):
            status = "FAIL"
        elif any(check.status == ReadinessSeverity.WARN for check in checks):
            status = "PASS_WITH_WARNINGS"
        else:
            status = "PASS"
        return cls(overall_status=status, checks=checks)
