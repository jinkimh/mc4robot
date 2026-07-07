"""Stage E bundle generator (ZIP + pipeline_summary.md)."""

from __future__ import annotations

import json
import zipfile
from datetime import datetime
from pathlib import Path

import yaml

from app.artifacts.store import session_store


_REQUIRED_FILES = [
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
    ("export", "readiness_result.json"),
    ("export", "evidence_index.json"),
]


def _count_items(path: Path, key: str) -> int:
    """Count items in a YAML/JSON file under a given key."""
    try:
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".json":
            data = json.loads(text)
        else:
            data = yaml.safe_load(text)
        val = data.get(key, [])
        return len(val) if isinstance(val, list) else 0
    except Exception:
        return 0


def generate_pipeline_summary(session_id: str) -> str:
    a_dir = session_store.get_stage_dir(session_id, "A")
    c_dir = session_store.get_stage_dir(session_id, "C")
    d_dir = session_store.get_stage_dir(session_id, "D")
    b_dir = session_store.get_stage_dir(session_id, "B")
    meta = session_store.get_session(session_id)

    node_count = _count_items(a_dir / "graph.json", "nodes")
    topic_count = _count_items(a_dir / "graph.json", "topics")
    chain_count = _count_items(a_dir / "chains.yaml", "chains")
    task_count = _count_items(c_dir / "tasks.yaml", "tasks")
    scenario_count = sum(1 for d in b_dir.iterdir() if d.is_dir()) if b_dir.exists() else 0

    # E2E status
    e2e_status = []
    e2e_path = c_dir / "e2e.csv"
    if e2e_path.exists():
        import csv
        with e2e_path.open(encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                e2e_status.append(row)

    readiness_path = session_store.get_stage_dir(session_id, "export") / "readiness_result.json"
    readiness = {}
    if readiness_path.exists():
        try:
            readiness = json.loads(readiness_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            readiness = {}
    if not isinstance(readiness, dict):
        readiness = {}
    raw_checks = readiness.get("checks", [])
    checks = [check for check in raw_checks if isinstance(check, dict)] if isinstance(raw_checks, list) else []
    fail_count = sum(1 for check in checks if check.get("status") == "FAIL")
    warn_count = sum(1 for check in checks if check.get("status") == "WARN")

    lines = [
        "# MC4ROS2 파이프라인 실행 요약\n",
        f"- **세션 ID**: `{session_id}`",
        f"- **생성 일시**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- **워크스페이스**: {meta.workspace_path or '미지정'}\n",
        "## Stage A: 시스템 인벤토리",
        f"- 노드: {node_count}개",
        f"- 토픽: {topic_count}개",
        f"- 확정 체인: {chain_count}개\n",
        "## Stage B: 트레이싱",
        f"- 시나리오: {scenario_count}개\n",
        "## Stage C: 상한 추정",
        f"- 분석 태스크: {task_count}개",
    ]

    for row in e2e_status:
        icon = "✅" if row.get("status") == "SAFE" else ("⚠️" if row.get("status") == "MARGINAL" else "❌")
        lines.append(f"- {icon} **{row.get('chain_id')}**: E2E={row.get('E2E_wc_ms')}ms / deadline={row.get('deadline_ms')}ms")

    lines += [
        "",
        "## Stage E Readiness",
        f"- Overall status: `{readiness.get('overall_status', 'UNKNOWN')}`",
        f"- FAIL checks: {fail_count}",
        f"- WARN checks: {warn_count}",
        "",
        "| Artifact | Included |",
        "|---|---|",
    ]
    for stage, fname in _REQUIRED_FILES:
        path = session_store.get_stage_dir(session_id, stage) / fname
        status = "✅" if path.exists() else "❌"
        lines.append(f"| {fname} | {status} |")

    return "\n".join(lines) + "\n"


def create_bundle(session_id: str) -> Path:
    """Create a ZIP bundle of all Stage E input artifacts."""
    export_dir = session_store.get_stage_dir(session_id, "export")
    export_dir.mkdir(parents=True, exist_ok=True)
    zip_path = export_dir / "stage_e_input.zip"

    summary_md = generate_pipeline_summary(session_id)
    summary_path = export_dir / "pipeline_summary.md"
    summary_path.write_text(summary_md, encoding="utf-8")

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        # Required artifacts
        for stage, fname in _REQUIRED_FILES:
            src = session_store.get_stage_dir(session_id, stage) / fname
            if src.exists():
                zf.write(src, arcname=fname)

        # scenario_meta files
        b_dir = session_store.get_stage_dir(session_id, "B")
        if b_dir.exists():
            for scenario_dir in b_dir.iterdir():
                meta_file = scenario_dir / "scenario_meta.json"
                if meta_file.exists():
                    zf.write(meta_file, arcname=f"scenario_meta/{scenario_dir.name}.json")

        # pipeline summary
        zf.write(summary_path, arcname="pipeline_summary.md")

    return zip_path
