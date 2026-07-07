"""Stage E readiness gate over Stage A-D artifacts."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from app.artifacts.io import dump_artifact, load_artifact
from app.artifacts.store import session_store
from app.models.evidence import (
    ReadinessCheck,
    ReadinessResult,
    ReadinessSeverity,
    UncertaintyFlag,
)


REQUIRED_ARTIFACTS: tuple[tuple[str, str], ...] = (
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
)

EMPIRICAL_SOURCE_TYPES = {
    "trace",
    "observed_trace",
    "observed",
    "sample_data",
    "sample-derived",
}
UNKNOWN_VALUES = {"", "unknown", "missing", "none", "null"}


def _check(
    check_id: str,
    status: ReadinessSeverity,
    affected_artifact: str,
    affected_entity: str = "",
    message: str = "",
    reason_code: str = "",
    recommended_action: str = "",
    acknowledgements: set[str] | None = None,
    uncertainty_flags: Iterable[UncertaintyFlag] = (),
    details: dict[str, Any] | None = None,
) -> ReadinessCheck:
    """Build a readiness check and apply acknowledgement state."""
    return ReadinessCheck(
        check_id=check_id,
        severity=status,
        status=status,
        affected_artifact=affected_artifact,
        affected_entity=affected_entity,
        message=message,
        reason_code=reason_code,
        recommended_action=recommended_action,
        acknowledged=status == ReadinessSeverity.WARN and check_id in (acknowledgements or set()),
        uncertainty_flags=list(uncertainty_flags),
        details=details or {},
    )


def _stage_path(session_id: str, stage: str, filename: str) -> Path:
    return session_store.get_stage_dir(session_id, stage) / filename


def _artifact_paths(session_id: str) -> dict[str, Path]:
    return {filename: _stage_path(session_id, stage, filename) for stage, filename in REQUIRED_ARTIFACTS}


def _load_if_present(
    path: Path,
    checks: list[ReadinessCheck] | None = None,
    artifact: str | None = None,
) -> Any:
    if not path.exists():
        return {}
    try:
        return load_artifact(path)
    except Exception as exc:
        if checks is not None:
            artifact_name = artifact or path.name
            _invalid_shape(
                checks,
                artifact_name,
                "/",
                f"{artifact_name} could not be parsed: {type(exc).__name__}: {exc}",
                details={
                    "exception_type": type(exc).__name__,
                    "exception_message": str(exc),
                },
            )
        return ""


def _shape_check_id(artifact: str, pointer: str) -> str:
    clean_pointer = pointer.strip("/") or "root"
    clean_pointer = clean_pointer.replace("/", ".").replace("*", "item")
    return f"artifact_shape.{artifact}.{clean_pointer}"


def _invalid_shape(
    checks: list[ReadinessCheck],
    artifact: str,
    pointer: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> None:
    checks.append(
        _check(
            check_id=_shape_check_id(artifact, pointer),
            status=ReadinessSeverity.FAIL,
            affected_artifact=artifact,
            affected_entity=pointer,
            message=message,
            reason_code="INVALID_ARTIFACT_SHAPE",
            recommended_action=f"Repair {artifact} so {pointer} matches the readiness contract.",
            details=details,
        )
    )


def _as_dict(
    value: Any,
    artifact: str,
    pointer: str,
    checks: list[ReadinessCheck],
    *,
    required: bool = False,
) -> dict[str, Any]:
    if isinstance(value, dict):
        if required and not value:
            _invalid_shape(checks, artifact, pointer, f"{artifact} {pointer} must not be empty.")
        return value
    if required or value not in (None, ""):
        _invalid_shape(checks, artifact, pointer, f"{artifact} {pointer} must be a mapping.")
    return {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _required_list(
    parent: dict[str, Any],
    key: str,
    artifact: str,
    checks: list[ReadinessCheck],
) -> list[Any]:
    value = parent.get(key)
    if not isinstance(value, list):
        _invalid_shape(checks, artifact, f"/{key}", f"{artifact} /{key} must be a list.")
        return []
    return value


def _optional_dict(
    parent: dict[str, Any],
    key: str,
    artifact: str,
    checks: list[ReadinessCheck],
) -> dict[str, Any]:
    if key not in parent or parent.get(key) in (None, ""):
        return {}
    return _as_dict(parent.get(key), artifact, f"/{key}", checks)


def _required_text(
    value: Any,
    artifact: str,
    checks: list[ReadinessCheck],
) -> str:
    if not isinstance(value, str) or not value.strip():
        _invalid_shape(checks, artifact, "/", f"{artifact} must contain non-empty text.")
        return ""
    return value


def _chain_id(chain: dict[str, Any], index: int) -> str:
    return str(chain.get("id") or f"chain_{index}")


def _task_id(task: dict[str, Any], index: int) -> str:
    return str(task.get("id") or task.get("task_id") or f"task_{index}")


def _timing_task_id(task: dict[str, Any], index: int) -> str:
    return str(task.get("task_id") or task.get("id") or f"task_{index}")


def _wcet_us(task: dict[str, Any]) -> Any:
    wcet = task.get("wcet")
    if isinstance(wcet, dict) and "C_wc_us" in wcet:
        return wcet.get("C_wc_us")
    return task.get("wcet_us")


def _is_positive_number(value: Any) -> bool:
    try:
        return float(value) > 0
    except (TypeError, ValueError):
        return False


def _verification_properties(verification: dict[str, Any]) -> set[str]:
    return {
        str(prop.get("chain_id"))
        for prop in _as_list(verification.get("properties"))
        if isinstance(prop, dict) and prop.get("chain_id")
    }


def _task_chain_ids(tasks: list[Any]) -> set[str]:
    chain_ids: set[str] = set()
    for task in tasks:
        if not isinstance(task, dict):
            continue
        for chain_id in _as_list(task.get("chain_ids")):
            chain_ids.add(str(chain_id))
    return chain_ids


def _qos_topics(qos_contract: dict[str, Any]) -> set[str]:
    return {
        str(contract.get("topic"))
        for contract in _as_list(qos_contract.get("contracts"))
        if isinstance(contract, dict) and contract.get("topic")
    }


def _arrival_topics(arrival_model: dict[str, Any]) -> set[str]:
    return {
        str(topic.get("name"))
        for topic in _as_list(arrival_model.get("topics"))
        if isinstance(topic, dict) and topic.get("name")
    }


def _collect_rmw_values(
    graph: dict[str, Any],
    qos_contract: dict[str, Any],
    verification: dict[str, Any],
    arrival_model: dict[str, Any],
) -> dict[str, set[str]]:
    values: dict[str, set[str]] = {
        "graph.meta.rmw": set(),
        "qos_contract.analysis_scope.rmw": set(),
        "verification_contract.assumptions.environment.rmw": set(),
        "arrival_model.topics.rmw": set(),
    }

    graph_meta = graph.get("meta") if isinstance(graph.get("meta"), dict) else {}
    graph_rmw = graph_meta.get("rmw")
    if graph_rmw:
        values["graph.meta.rmw"].add(str(graph_rmw))

    qos_scope = qos_contract.get("analysis_scope") if isinstance(qos_contract.get("analysis_scope"), dict) else {}
    qos_rmw = qos_scope.get("rmw")
    if qos_rmw:
        values["qos_contract.analysis_scope.rmw"].add(str(qos_rmw))

    assumptions = verification.get("assumptions") if isinstance(verification.get("assumptions"), dict) else {}
    environment = assumptions.get("environment") if isinstance(assumptions.get("environment"), dict) else {}
    verification_rmw = environment.get("rmw")
    if verification_rmw:
        values["verification_contract.assumptions.environment.rmw"].add(str(verification_rmw))

    for topic in _as_list(arrival_model.get("topics")):
        if isinstance(topic, dict) and topic.get("rmw"):
            values["arrival_model.topics.rmw"].add(str(topic["rmw"]))

    return values


def _assumption_value(verification: dict[str, Any], key: str) -> str:
    assumptions = verification.get("assumptions") if isinstance(verification.get("assumptions"), dict) else {}
    return str(assumptions.get(key) or "").strip().lower()


def _artifact_contains(path: Path, needle: str) -> bool:
    if not path.exists():
        return False
    return needle in path.read_text(encoding="utf-8").lower()


def _scenario_meta_uncertainty_paths(session_id: str) -> list[tuple[str, Path]]:
    b_dir = session_store.get_stage_dir(session_id, "B")
    paths: list[tuple[str, Path]] = []
    root_meta = b_dir / "scenario_meta.json"
    if root_meta.exists():
        paths.append(("scenario_meta.json", root_meta))
    if b_dir.exists():
        for meta_path in sorted(b_dir.glob("*/scenario_meta.json")):
            scenario_name = meta_path.parent.name
            paths.append((f"scenario_meta/{scenario_name}.json", meta_path))
    return paths


def run_readiness(
    session_id: str,
    acknowledgements: Iterable[str] | None = None,
) -> ReadinessResult:
    """Evaluate whether a session is ready for Stage E export."""
    ack_set = set(acknowledgements or [])
    paths = _artifact_paths(session_id)
    checks: list[ReadinessCheck] = []

    for _, filename in REQUIRED_ARTIFACTS:
        path = paths[filename]
        exists = path.exists()
        checks.append(
            _check(
                check_id=f"artifact.{filename}",
                status=ReadinessSeverity.PASS if exists else ReadinessSeverity.FAIL,
                affected_artifact=filename,
                message=(
                    f"{filename} is present."
                    if exists
                    else f"{filename} is required before Stage E export."
                ),
                reason_code="ARTIFACT_PRESENT" if exists else "MISSING_ARTIFACT",
                recommended_action=(
                    "No action required."
                    if exists
                    else "Run the producing stage or provide the missing artifact."
                ),
                acknowledgements=ack_set,
            )
        )

    graph = _load_if_present(paths["graph.json"], checks, "graph.json")
    chains_data = _load_if_present(paths["chains.yaml"], checks, "chains.yaml")
    qos_contract = _load_if_present(paths["qos_contract.yaml"], checks, "qos_contract.yaml")
    verification = _load_if_present(
        paths["verification_contract.yaml"],
        checks,
        "verification_contract.yaml",
    )
    tasks_data = _load_if_present(paths["tasks.yaml"], checks, "tasks.yaml")
    timing_bounds = _load_if_present(paths["timing_bounds.yaml"], checks, "timing_bounds.yaml")
    arrival_model = _load_if_present(paths["arrival_model.yaml"], checks, "arrival_model.yaml")

    graph = (
        _as_dict(graph, "graph.json", "/", checks, required=True)
        if paths["graph.json"].exists()
        else {}
    )
    chains_data = (
        _as_dict(chains_data, "chains.yaml", "/", checks, required=True)
        if paths["chains.yaml"].exists()
        else {}
    )
    qos_contract = (
        _as_dict(qos_contract, "qos_contract.yaml", "/", checks, required=True)
        if paths["qos_contract.yaml"].exists()
        else {}
    )
    verification = (
        _as_dict(verification, "verification_contract.yaml", "/", checks, required=True)
        if paths["verification_contract.yaml"].exists()
        else {}
    )
    tasks_data = (
        _as_dict(tasks_data, "tasks.yaml", "/", checks, required=True)
        if paths["tasks.yaml"].exists()
        else {}
    )
    timing_bounds = (
        _as_dict(timing_bounds, "timing_bounds.yaml", "/", checks, required=True)
        if paths["timing_bounds.yaml"].exists()
        else {}
    )
    arrival_model = (
        _as_dict(arrival_model, "arrival_model.yaml", "/", checks, required=True)
        if paths["arrival_model.yaml"].exists()
        else {}
    )

    if paths["graph.json"].exists():
        _required_list(graph, "nodes", "graph.json", checks)
        _required_list(graph, "topics", "graph.json", checks)
        _optional_dict(graph, "meta", "graph.json", checks)
    if paths["qos_contract.yaml"].exists():
        _required_list(qos_contract, "contracts", "qos_contract.yaml", checks)
        _optional_dict(qos_contract, "analysis_scope", "qos_contract.yaml", checks)
    if paths["verification_contract.yaml"].exists():
        assumptions = _optional_dict(
            verification,
            "assumptions",
            "verification_contract.yaml",
            checks,
        )
        if assumptions:
            _optional_dict(
                assumptions,
                "environment",
                "verification_contract.yaml",
                checks,
            )
        _required_list(verification, "properties", "verification_contract.yaml", checks)
    if paths["tasks.yaml"].exists():
        _required_list(tasks_data, "tasks", "tasks.yaml", checks)
    if paths["timing_bounds.yaml"].exists():
        _required_list(timing_bounds, "tasks", "timing_bounds.yaml", checks)
        _optional_dict(timing_bounds, "policy", "timing_bounds.yaml", checks)
    if paths["arrival_model.yaml"].exists():
        _required_list(arrival_model, "topics", "arrival_model.yaml", checks)
        source = str(arrival_model.get("source", "")).lower()
        if source in {"sample_data", "synthetic", "seed"}:
            checks.append(
                _check(
                    check_id="provenance.arrival_model",
                    status=ReadinessSeverity.WARN,
                    affected_artifact="arrival_model.yaml",
                    message=f"arrival_model.yaml uses non-real evidence source: {source}",
                    reason_code="SAMPLE_EVIDENCE_USED",
                    recommended_action=(
                        "Run Stage D with performance_test and replace seed artifacts before "
                        "treating the bundle as real evidence."
                    ),
                    acknowledgements=ack_set,
                )
            )
    if paths["e2e.csv"].exists():
        _required_text(_load_if_present(paths["e2e.csv"], checks, "e2e.csv"), "e2e.csv", checks)
    if paths["bounds_report.md"].exists():
        _required_text(
            _load_if_present(paths["bounds_report.md"], checks, "bounds_report.md"),
            "bounds_report.md",
            checks,
        )
    if paths["rmw_sensitivity.md"].exists():
        _required_text(
            _load_if_present(paths["rmw_sensitivity.md"], checks, "rmw_sensitivity.md"),
            "rmw_sensitivity.md",
            checks,
        )

    chains = _as_list(chains_data.get("chains"))
    tasks = _as_list(tasks_data.get("tasks"))
    task_chain_ids = _task_chain_ids(tasks)
    property_chain_ids = _verification_properties(verification)
    qos_topic_names = _qos_topics(qos_contract)
    arrival_topic_names = _arrival_topics(arrival_model)

    for index, chain in enumerate(chains):
        if not isinstance(chain, dict):
            continue
        chain_id = _chain_id(chain, index)
        deadline = chain.get("deadline_ms")
        checks.append(
            _check(
                check_id=f"chain.deadline.{chain_id}",
                status=ReadinessSeverity.PASS if _is_positive_number(deadline) else ReadinessSeverity.FAIL,
                affected_artifact="chains.yaml",
                affected_entity=chain_id,
                message=(
                    f"Chain {chain_id} declares deadline_ms={deadline}."
                    if _is_positive_number(deadline)
                    else f"Chain {chain_id} must declare a positive deadline_ms."
                ),
                reason_code="CHAIN_DEADLINE_PRESENT" if _is_positive_number(deadline) else "MISSING_CHAIN_DEADLINE",
                recommended_action="Set a positive deadline_ms in chains.yaml.",
                acknowledgements=ack_set,
            )
        )

        checks.append(
            _check(
                check_id=f"chain.tasks.{chain_id}",
                status=ReadinessSeverity.PASS if chain_id in task_chain_ids else ReadinessSeverity.FAIL,
                affected_artifact="tasks.yaml",
                affected_entity=chain_id,
                message=(
                    f"Chain {chain_id} appears in task chain_ids."
                    if chain_id in task_chain_ids
                    else f"Chain {chain_id} is not covered by any task chain_ids."
                ),
                reason_code="CHAIN_TASKS_PRESENT" if chain_id in task_chain_ids else "MISSING_CHAIN_TASKS",
                recommended_action="Add the chain id to at least one task in tasks.yaml.",
                acknowledgements=ack_set,
            )
        )

        checks.append(
            _check(
                check_id=f"chain.property.{chain_id}",
                status=ReadinessSeverity.PASS if chain_id in property_chain_ids else ReadinessSeverity.FAIL,
                affected_artifact="verification_contract.yaml",
                affected_entity=chain_id,
                message=(
                    f"Chain {chain_id} has a verification property."
                    if chain_id in property_chain_ids
                    else f"Chain {chain_id} has no matching verification property."
                ),
                reason_code="CHAIN_PROPERTY_PRESENT" if chain_id in property_chain_ids else "MISSING_CHAIN_PROPERTY",
                recommended_action="Add a verification property with this chain_id.",
                acknowledgements=ack_set,
            )
        )

        for topic in _as_list(chain.get("topics")):
            topic_name = str(topic)
            checks.append(
                _check(
                    check_id=f"chain.qos.{chain_id}.{topic_name}",
                    status=ReadinessSeverity.PASS if topic_name in qos_topic_names else ReadinessSeverity.FAIL,
                    affected_artifact="qos_contract.yaml",
                    affected_entity=topic_name,
                    message=(
                        f"Topic {topic_name} has a QoS contract."
                        if topic_name in qos_topic_names
                        else f"Topic {topic_name} is missing from QoS contracts."
                    ),
                    reason_code="CHAIN_QOS_PRESENT" if topic_name in qos_topic_names else "MISSING_CHAIN_QOS",
                    recommended_action="Add the topic to qos_contract.yaml contracts.",
                    acknowledgements=ack_set,
                )
            )
            checks.append(
                _check(
                    check_id=f"chain.arrival.{chain_id}.{topic_name}",
                    status=ReadinessSeverity.PASS if topic_name in arrival_topic_names else ReadinessSeverity.FAIL,
                    affected_artifact="arrival_model.yaml",
                    affected_entity=topic_name,
                    message=(
                        f"Topic {topic_name} has an arrival model."
                        if topic_name in arrival_topic_names
                        else f"Topic {topic_name} is missing from arrival_model topics."
                    ),
                    reason_code="CHAIN_ARRIVAL_PRESENT"
                    if topic_name in arrival_topic_names
                    else "MISSING_CHAIN_ARRIVAL",
                    recommended_action="Add the topic to arrival_model.yaml topics.",
                    acknowledgements=ack_set,
                )
            )

    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            continue
        task_id = _task_id(task, index)
        wcet = _wcet_us(task)
        checks.append(
            _check(
                check_id=f"timing.wcet.{task_id}",
                status=ReadinessSeverity.PASS if _is_positive_number(wcet) else ReadinessSeverity.FAIL,
                affected_artifact="tasks.yaml",
                affected_entity=task_id,
                message=(
                    f"Task {task_id} has positive WCET {wcet} us."
                    if _is_positive_number(wcet)
                    else f"Task {task_id} must have positive WCET."
                ),
                reason_code="WCET_POSITIVE" if _is_positive_number(wcet) else "NON_POSITIVE_WCET",
                recommended_action="Set wcet.C_wc_us or wcet_us to a positive value.",
                acknowledgements=ack_set,
            )
        )

    timing_tasks = _as_list(timing_bounds.get("tasks"))
    timing_policy = timing_bounds.get("policy") if isinstance(timing_bounds.get("policy"), dict) else {}
    minimum_sample_count = timing_policy.get("minimum_sample_count", 1000)
    for index, task in enumerate(timing_tasks):
        if not isinstance(task, dict):
            continue
        task_id = _timing_task_id(task, index)
        bound_kind = task.get("bound_kind")
        checks.append(
            _check(
                check_id=f"timing.bound_kind.{task_id}",
                status=ReadinessSeverity.PASS if bound_kind else ReadinessSeverity.FAIL,
                affected_artifact="timing_bounds.yaml",
                affected_entity=task_id,
                message=(
                    f"Timing bound for {task_id} declares bound_kind={bound_kind}."
                    if bound_kind
                    else f"Timing bound for {task_id} must declare bound_kind."
                ),
                reason_code="BOUND_KIND_PRESENT" if bound_kind else "MISSING_BOUND_KIND",
                recommended_action="Add bound_kind to the timing bound task entry.",
                acknowledgements=ack_set,
            )
        )

        source_type = str(task.get("source_type") or task.get("source") or "").lower()
        empirical_marked_analytical = (
            bound_kind == "analytical_upper_bound" and source_type in EMPIRICAL_SOURCE_TYPES
        )
        checks.append(
            _check(
                check_id=f"timing.bound_source.{task_id}",
                status=ReadinessSeverity.FAIL
                if empirical_marked_analytical
                else ReadinessSeverity.PASS,
                affected_artifact="timing_bounds.yaml",
                affected_entity=task_id,
                message=(
                    f"Task {task_id} uses empirical source {source_type} as an analytical upper bound."
                    if empirical_marked_analytical
                    else f"Task {task_id} timing bound source is compatible with bound_kind."
                ),
                reason_code="EMPIRICAL_MARKED_ANALYTICAL"
                if empirical_marked_analytical
                else "BOUND_SOURCE_CONSISTENT",
                recommended_action=(
                    "Mark the bound as observed/empirical or provide a real analytical derivation."
                    if empirical_marked_analytical
                    else "No action required."
                ),
                acknowledgements=ack_set,
                uncertainty_flags=(
                    [UncertaintyFlag.EMPIRICAL_ESTIMATE_USED_AS_BOUND]
                    if empirical_marked_analytical
                    else []
                ),
            )
        )

        sample_count = task.get("sample_count")
        if sample_count is not None:
            try:
                low_sample_count = int(sample_count) < int(minimum_sample_count)
            except (TypeError, ValueError):
                low_sample_count = True
            if low_sample_count:
                checks.append(
                    _check(
                        check_id=f"timing.sample_count.{task_id}",
                        status=ReadinessSeverity.WARN,
                        affected_artifact="timing_bounds.yaml",
                        affected_entity=task_id,
                        message=(
                            f"Task {task_id} has sample_count={sample_count} below "
                            f"minimum_sample_count={minimum_sample_count}."
                        ),
                        reason_code="LOW_SAMPLE_COUNT",
                        recommended_action="Collect more trace samples or acknowledge the uncertainty.",
                        acknowledgements=ack_set,
                        uncertainty_flags=[UncertaintyFlag.LOW_SAMPLE_COUNT],
                    )
                )

    rmw_sources = _collect_rmw_values(
        graph,
        qos_contract,
        verification,
        arrival_model,
    )
    rmw_values = {value for values in rmw_sources.values() for value in values}
    rmw_conflict = len(rmw_values) > 1
    checks.append(
        _check(
            check_id="assumption.rmw_consistency",
            status=ReadinessSeverity.FAIL if rmw_conflict else ReadinessSeverity.PASS,
            affected_artifact="graph.json",
            affected_entity="rmw",
            message=(
                f"RMW values conflict across artifacts: {rmw_sources}."
                if rmw_conflict
                else "RMW values are consistent across available artifacts."
            ),
            reason_code="RMW_CONFLICT" if rmw_conflict else "RMW_CONSISTENT",
            recommended_action=(
                "Align RMW assumptions across graph, QoS, verification, and arrival artifacts."
                if rmw_conflict
                else "No action required."
            ),
            acknowledgements=ack_set,
            uncertainty_flags=[UncertaintyFlag.STATIC_RUNTIME_CONFLICT] if rmw_conflict else [],
            details={"rmw_sources": {key: sorted(values) for key, values in rmw_sources.items()}},
        )
    )

    for assumption_key, reason, flag in (
        (
            "executor_model",
            "UNKNOWN_EXECUTOR_SEMANTICS",
            UncertaintyFlag.UNKNOWN_EXECUTOR_SEMANTICS,
        ),
        (
            "callback_group_semantics",
            "UNKNOWN_CALLBACK_GROUP_SEMANTICS",
            UncertaintyFlag.UNKNOWN_CALLBACK_GROUP_SEMANTICS,
        ),
    ):
        value = _assumption_value(verification, assumption_key)
        unknown = value in UNKNOWN_VALUES
        checks.append(
            _check(
                check_id=f"assumption.{assumption_key}",
                status=ReadinessSeverity.WARN if unknown else ReadinessSeverity.PASS,
                affected_artifact="verification_contract.yaml",
                affected_entity=assumption_key,
                message=(
                    f"{assumption_key} is unknown or missing."
                    if unknown
                    else f"{assumption_key} is declared as {value}."
                ),
                reason_code=reason if unknown else f"{assumption_key.upper()}_KNOWN",
                recommended_action=(
                    f"Declare {assumption_key} in verification_contract.yaml assumptions."
                    if unknown
                    else "No action required."
                ),
                acknowledgements=ack_set,
                uncertainty_flags=[flag] if unknown else [],
            )
        )

    uncertainty_artifacts = (
        *_scenario_meta_uncertainty_paths(session_id),
        ("arrival_model.yaml", paths["arrival_model.yaml"]),
        ("tasks.yaml", paths["tasks.yaml"]),
    )
    for filename, path in uncertainty_artifacts:
        if _artifact_contains(path, "sample_data") or _artifact_contains(path, "sample_trace"):
            checks.append(
                _check(
                    check_id=f"uncertainty.sample_data.{filename}",
                    status=ReadinessSeverity.WARN,
                    affected_artifact=filename,
                    affected_entity="sample_trace",
                    message=f"{filename} indicates sample data or sample trace use.",
                    reason_code="SAMPLE_TRACE_USED",
                    recommended_action="Replace with project evidence or acknowledge the uncertainty.",
                    acknowledgements=ack_set,
                    uncertainty_flags=[UncertaintyFlag.SAMPLE_TRACE],
                )
            )
        if _artifact_contains(path, "partial_scenario_failure"):
            checks.append(
                _check(
                    check_id=f"uncertainty.partial_failure.{filename}",
                    status=ReadinessSeverity.WARN,
                    affected_artifact=filename,
                    affected_entity="partial_scenario_failure",
                    message=f"{filename} records a partial scenario failure.",
                    reason_code="PARTIAL_SCENARIO_FAILURE",
                    recommended_action="Resolve the partial failure or acknowledge the uncertainty.",
                    acknowledgements=ack_set,
                    uncertainty_flags=[UncertaintyFlag.PARTIAL_SCENARIO_FAILURE],
                )
            )

    return ReadinessResult.from_checks(checks)


def write_readiness_result(
    session_id: str,
    acknowledgements: Iterable[str] | None = None,
) -> ReadinessResult:
    """Run readiness and persist export/readiness_result.json."""
    result = run_readiness(session_id, acknowledgements=acknowledgements)
    export_path = session_store.get_stage_dir(session_id, "export") / "readiness_result.json"
    dump_artifact(export_path, result.model_dump(mode="json"))
    return result
