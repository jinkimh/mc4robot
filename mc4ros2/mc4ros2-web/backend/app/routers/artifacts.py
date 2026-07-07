"""Generic artifact GET/PUT router for all stages."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse, JSONResponse

from app.artifacts.store import session_store

router = APIRouter(prefix="/api/session/{session_id}/artifacts", tags=["artifacts"])

# Allowed artifact names and their home stage directories
_ARTIFACT_STAGE: dict[str, str] = {
    "graph.json": "A",
    "chains.yaml": "A",
    "qos_contract.yaml": "A",
    "verification_contract.yaml": "A",
    "tasks.yaml": "C",
    "e2e.csv": "C",
    "timing_bounds.yaml": "C",
    "bounds_report.md": "C",
    "arrival_model.yaml": "D",
    "rmw_sensitivity.md": "D",
    "scenario_meta.json": "B",
    "execution_graph.json": "B",
    "preflight_history.json": "B",
    "preflight_latest.json": "B",
    "readiness_result.json": "export",
    "evidence_index.json": "export",
    "pipeline_summary.md": "export",
}

_TEXT_TYPES = {".md", ".csv"}

_EDITABLE_CONTRACT_ARTIFACTS = {
    "chains.yaml",
    "qos_contract.yaml",
    "verification_contract.yaml",
    "timing_bounds.yaml",
    "arrival_model.yaml",
}


def _override_entry(actor: str) -> dict[str, str]:
    return {
        "actor": actor,
        "timestamp": datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
        "source": "artifact_editor",
    }


def _mark_dict_override(value: dict[str, Any], actor: str) -> dict[str, Any]:
    value = dict(value)
    value["user_override"] = True
    value["source"] = "user_override"
    history = list(value.get("override_history") or [])
    history.append(_override_entry(actor))
    value["override_history"] = history
    return value


def _mark_user_override(name: str, data: Any, actor: str = "local_user") -> Any:
    if name not in _EDITABLE_CONTRACT_ARTIFACTS:
        return data
    if not isinstance(data, dict):
        return data
    marked = dict(data)
    for key in ("chains", "contracts", "properties", "tasks", "topics"):
        if isinstance(marked.get(key), list):
            marked[key] = [
                _mark_dict_override(item, actor) if isinstance(item, dict) else item
                for item in marked[key]
            ]
    if not any(
        isinstance(marked.get(key), list)
        for key in ("chains", "contracts", "properties", "tasks", "topics")
    ):
        marked = _mark_dict_override(marked, actor)
    return marked


def _resolve(session_id: str, name: str) -> Path:
    stage = _ARTIFACT_STAGE.get(name)
    if not stage:
        raise HTTPException(status_code=400, detail=f"Unknown artifact: {name}")
    path = session_store.get_stage_dir(session_id, stage) / name
    return path


@router.get("/{name}")
async def get_artifact(session_id: str, name: str):
    path = _resolve(session_id, name)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"{name} not found")

    suffix = path.suffix.lower()
    if suffix in _TEXT_TYPES:
        return PlainTextResponse(path.read_text(encoding="utf-8"))
    if suffix == ".json":
        return JSONResponse(json.loads(path.read_text(encoding="utf-8")))
    if suffix in {".yaml", ".yml"}:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return JSONResponse(data)
    return PlainTextResponse(path.read_text(encoding="utf-8"))


@router.put("/{name}")
async def save_artifact(session_id: str, name: str, request: Request):
    """Save user-edited artifact content. Accepts JSON body or plain text."""
    path = _resolve(session_id, name)
    path.parent.mkdir(parents=True, exist_ok=True)

    content_type = request.headers.get("content-type", "")
    raw = await request.body()

    suffix = path.suffix.lower()

    if "application/json" in content_type or suffix == ".json":
        # Parse JSON body and save (as JSON for .json, YAML-serialized for .yaml)
        try:
            data: Any = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON body") from exc
        data = _mark_user_override(name, data)
        if suffix in {".yaml", ".yml"}:
            path.write_text(yaml.dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        else:
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        # Plain text (user manually edited YAML/Markdown)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="Invalid UTF-8 body") from exc
        path.write_text(text, encoding="utf-8")

    return {"saved": True, "path": str(path), "size_bytes": path.stat().st_size}
