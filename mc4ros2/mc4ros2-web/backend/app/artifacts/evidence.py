"""Build evidence_index.json from session artifacts."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.artifacts.io import dump_artifact, load_artifact, summarize_value, yaml_path_join
from app.artifacts.store import session_store
from app.models.evidence import EvidenceIndex, EvidenceRecord, SourceType, UncertaintyFlag


_STAGE_ARTIFACTS: list[tuple[str, str]] = [
    ("A", "graph.json"),
    ("A", "chains.yaml"),
    ("A", "qos_contract.yaml"),
    ("A", "verification_contract.yaml"),
    ("B", "scenario_meta.json"),
    ("C", "tasks.yaml"),
    ("C", "e2e.csv"),
    ("C", "timing_bounds.yaml"),
    ("C", "bounds_report.md"),
    ("D", "arrival_model.yaml"),
    ("D", "rmw_sensitivity.md"),
    ("export", "pipeline_summary.md"),
]


def _source_type(raw: Any) -> SourceType:
    if isinstance(raw, str):
        normalized = raw.lower()
        for item in SourceType:
            if normalized == item.value:
                return item
    return SourceType.UNKNOWN


def _flags_for_value(value: Any, inherited_source: SourceType) -> list[UncertaintyFlag]:
    flags: set[UncertaintyFlag] = set()
    if inherited_source == SourceType.USER_OVERRIDE:
        flags.add(UncertaintyFlag.MANUAL_OVERRIDE)
    if isinstance(value, dict):
        if value.get("user_override") is True or value.get("bound_kind") == "user_override":
            flags.add(UncertaintyFlag.MANUAL_OVERRIDE)
        if value.get("source") == "sample_data" or value.get("source_type") == "sample_data":
            flags.add(UncertaintyFlag.SAMPLE_TRACE)
        confidence = str(value.get("confidence", "")).lower()
        if confidence == "low":
            flags.add(UncertaintyFlag.LOW_SAMPLE_COUNT)
        for raw_flag in value.get("uncertainty_flags", []) or []:
            try:
                flags.add(UncertaintyFlag(raw_flag))
            except ValueError:
                continue
    return sorted(flags, key=lambda item: item.value)


@dataclass(frozen=True)
class _EvidenceMetadata:
    source_type: SourceType = SourceType.UNKNOWN
    source_reference: str = ""
    generated_command: str | None = None
    exit_status: int | None = None
    tool_version: str | None = None
    parser_version: str | None = None
    confidence: str = "unknown"
    uncertainty_flags: list[UncertaintyFlag] = field(default_factory=list)

    def with_dict(self, value: dict[str, Any]) -> "_EvidenceMetadata":
        explicit_source = "source" in value or "source_type" in value
        explicit_source_type = _source_type(value.get("source") or value.get("source_type"))
        source_type = explicit_source_type
        if not explicit_source:
            source_type = self.source_type

        source_reference_default = "" if explicit_source else self.source_reference
        command_default = None if explicit_source else self.generated_command
        exit_status_default = None if explicit_source else self.exit_status
        tool_version_default = None if explicit_source else self.tool_version
        parser_version_default = None if explicit_source else self.parser_version
        confidence_default = "unknown" if explicit_source else self.confidence

        command = value.get("generated_command", value.get("command", command_default))
        flags = set() if explicit_source else set(self.uncertainty_flags)
        flags.update(_flags_for_value(value, source_type))

        return _EvidenceMetadata(
            source_type=source_type,
            source_reference=_metadata_string(value, "source_reference", source_reference_default),
            generated_command=command,
            exit_status=value.get("exit_status", exit_status_default),
            tool_version=_metadata_optional_string(value, "tool_version", tool_version_default),
            parser_version=_metadata_optional_string(value, "parser_version", parser_version_default),
            confidence=_metadata_string(value, "confidence", confidence_default),
            uncertainty_flags=sorted(flags, key=lambda item: item.value),
        )


def _metadata_string(value: dict[str, Any], key: str, default: str) -> str:
    raw = value.get(key)
    if raw is None:
        return default
    return str(raw)


def _metadata_optional_string(value: dict[str, Any], key: str, default: str | None) -> str | None:
    raw = value.get(key)
    if raw is None:
        return default
    return str(raw)


def _walk_records(
    artifact_path: str,
    value: Any,
    pointer_parts: tuple[str | int, ...] = (),
    inherited_metadata: _EvidenceMetadata | None = None,
) -> list[EvidenceRecord]:
    metadata = inherited_metadata or _EvidenceMetadata()
    if isinstance(value, dict):
        current_metadata = metadata.with_dict(value)
        records: list[EvidenceRecord] = []
        for key, child in value.items():
            records.extend(_walk_records(artifact_path, child, (*pointer_parts, key), current_metadata))
        if pointer_parts:
            records.append(
                EvidenceRecord(
                    artifact_path=artifact_path,
                    pointer=yaml_path_join(*pointer_parts),
                    value_summary=summarize_value(value),
                    source_type=current_metadata.source_type,
                    source_reference=current_metadata.source_reference,
                    generated_command=current_metadata.generated_command,
                    exit_status=current_metadata.exit_status,
                    tool_version=current_metadata.tool_version,
                    parser_version=current_metadata.parser_version,
                    confidence=current_metadata.confidence,
                    uncertainty_flags=current_metadata.uncertainty_flags,
                )
            )
        return records
    if isinstance(value, list):
        records = []
        for index, child in enumerate(value):
            records.extend(_walk_records(artifact_path, child, (*pointer_parts, index), metadata))
        return records
    return [
        EvidenceRecord(
            artifact_path=artifact_path,
            pointer=yaml_path_join(*pointer_parts) if pointer_parts else "/",
            value_summary=summarize_value(value),
            source_type=metadata.source_type,
            source_reference=metadata.source_reference,
            generated_command=metadata.generated_command,
            exit_status=metadata.exit_status,
            tool_version=metadata.tool_version,
            parser_version=metadata.parser_version,
            confidence=metadata.confidence,
            uncertainty_flags=metadata.uncertainty_flags,
        )
    ]


def _artifact_path(session_id: str, stage: str, name: str) -> Path:
    return session_store.get_stage_dir(session_id, stage) / name


def _scenario_meta_paths(session_id: str) -> list[tuple[str, Path]]:
    """Return root and per-scenario Stage B metadata paths."""
    b_dir = session_store.get_stage_dir(session_id, "B")
    paths: list[tuple[str, Path]] = []
    root_meta = b_dir / "scenario_meta.json"
    if root_meta.exists():
        paths.append(("B/scenario_meta.json", root_meta))
    if b_dir.exists():
        for meta_path in sorted(b_dir.glob("*/scenario_meta.json")):
            scenario_name = meta_path.parent.name
            paths.append((f"B/{scenario_name}/scenario_meta.json", meta_path))
    return paths


def _append_artifact_records(records: list[EvidenceRecord], artifact_path: str, path: Path) -> None:
    data = load_artifact(path)
    if isinstance(data, str):
        records.append(
            EvidenceRecord(
                artifact_path=artifact_path,
                pointer="/",
                value_summary=summarize_value(data),
                source_type=SourceType.DERIVED,
            )
        )
    else:
        records.extend(_walk_records(artifact_path, data))


def build_evidence_index(session_id: str) -> EvidenceIndex:
    records: list[EvidenceRecord] = []
    for stage, name in _STAGE_ARTIFACTS:
        if stage == "B" and name == "scenario_meta.json":
            for artifact_path, path in _scenario_meta_paths(session_id):
                _append_artifact_records(records, artifact_path, path)
            continue
        path = _artifact_path(session_id, stage, name)
        if not path.exists():
            continue
        _append_artifact_records(records, f"{stage}/{name}", path)
    return EvidenceIndex(records=records)


def write_evidence_index(session_id: str) -> EvidenceIndex:
    index = build_evidence_index(session_id)
    path = session_store.get_stage_dir(session_id, "export") / "evidence_index.json"
    dump_artifact(path, index.model_dump(mode="json"))
    return index
