"""Compatibility checklist wrapper backed by the Stage E readiness gate."""

from __future__ import annotations

from typing import Any, Iterable

from app.artifacts import readiness


def run_checklist(
    session_id: str,
    acknowledgements: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Return readiness checks in the legacy checklist item shape."""
    result = readiness.run_readiness(session_id, acknowledgements=acknowledgements)
    return [
        {
            "item": check.check_id,
            "status": check.status.value,
            "detail": check.message,
            "reason_code": check.reason_code,
            "affected_artifact": check.affected_artifact,
            "affected_entity": check.affected_entity,
            "recommended_action": check.recommended_action,
            "acknowledged": check.acknowledged,
            "uncertainty_flags": [flag.value for flag in check.uncertainty_flags],
        }
        for check in result.checks
    ]
