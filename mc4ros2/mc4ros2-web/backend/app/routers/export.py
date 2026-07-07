"""Export router: readiness validation, Stage E bundle generation, and download."""

import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from app.artifacts.checklist import run_checklist
from app.artifacts.evidence import write_evidence_index
from app.artifacts.readiness import write_readiness_result
from app.artifacts.store import session_store
from app.export.bundler import create_bundle
from app.models.evidence import ReadinessSeverity

router = APIRouter(prefix="/api/session/{session_id}/export", tags=["export"])
_ACKNOWLEDGEMENTS_FILE = "acknowledgements.json"


class AcknowledgementRequest(BaseModel):
    check_ids: list[str] = []


def _ensure_session(session_id: str) -> None:
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")


def _acknowledgements_path(session_id: str):
    return session_store.get_stage_dir(session_id, "export") / _ACKNOWLEDGEMENTS_FILE


def _load_acknowledgements(session_id: str) -> set[str]:
    path = _acknowledgements_path(session_id)
    if not path.exists():
        return set()
    try:
        import json

        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return set()
    if not isinstance(data, list):
        return set()
    return {str(item) for item in data if isinstance(item, str) and item}


def _save_acknowledgements(session_id: str, check_ids: set[str]) -> None:
    import json

    path = _acknowledgements_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(sorted(check_ids), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def _demo_seed_dir() -> Path:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "benchmarks" / "mc4ros2_demo_ws" / "mc4ros2_seed_artifacts"
        if candidate.exists():
            return candidate
    raise HTTPException(status_code=404, detail="Demo seed artifacts not found")


def _copy_tree_contents(src: Path, dst: Path) -> None:
    for path in src.rglob("*"):
        rel_path = path.relative_to(src)
        target = dst / rel_path
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)


@router.get("/checklist")
async def get_checklist(session_id: str):
    _ensure_session(session_id)
    return run_checklist(session_id)


@router.get("/readiness")
async def get_readiness(session_id: str):
    _ensure_session(session_id)
    result = write_readiness_result(
        session_id,
        acknowledgements=_load_acknowledgements(session_id),
    )
    write_evidence_index(session_id)
    return result.model_dump(mode="json")


@router.post("/acknowledge")
async def acknowledge_readiness(session_id: str, request: AcknowledgementRequest):
    _ensure_session(session_id)
    acknowledgements = _load_acknowledgements(session_id) | set(request.check_ids)
    _save_acknowledgements(session_id, acknowledgements)
    result = write_readiness_result(session_id, acknowledgements=acknowledgements)
    write_evidence_index(session_id)
    return result.model_dump(mode="json")


@router.post("/demo-seed")
async def load_demo_seed(session_id: str):
    _ensure_session(session_id)
    seed_dir = _demo_seed_dir()
    session_dir = session_store.get_session_dir(session_id)
    _copy_tree_contents(seed_dir, session_dir)
    result = write_readiness_result(
        session_id,
        acknowledgements=_load_acknowledgements(session_id),
    )
    write_evidence_index(session_id)
    return {
        "status": "seeded",
        "seed_dir": str(seed_dir),
        "overall_status": result.overall_status,
        "fail_count": sum(1 for check in result.checks if check.status == ReadinessSeverity.FAIL),
        "warn_count": sum(1 for check in result.checks if check.status == ReadinessSeverity.WARN),
    }


@router.post("")
async def generate_bundle(session_id: str, request: AcknowledgementRequest | None = None):
    _ensure_session(session_id)
    acknowledgements = _load_acknowledgements(session_id)
    if request:
        acknowledgements |= set(request.check_ids)
        _save_acknowledgements(session_id, acknowledgements)
    readiness = write_readiness_result(session_id, acknowledgements=acknowledgements)
    write_evidence_index(session_id)

    if readiness.has_blocking_failures:
        failures = [
            check.check_id
            for check in readiness.checks
            if check.status == ReadinessSeverity.FAIL
        ]
        raise HTTPException(
            status_code=400,
            detail=f"{len(failures)} readiness failure(s): {', '.join(failures)}",
        )
    if readiness.has_unacknowledged_warnings:
        warnings = [
            check.check_id
            for check in readiness.checks
            if check.status == ReadinessSeverity.WARN and not check.acknowledged
        ]
        raise HTTPException(
            status_code=400,
            detail=f"{len(warnings)} unacknowledged warning(s): {', '.join(warnings)}",
        )

    zip_path = create_bundle(session_id)
    session_store.update_stage_status(session_id, "export", "complete")
    return {"zip_path": str(zip_path), "size_bytes": zip_path.stat().st_size}


@router.get("/download")
async def download_bundle(session_id: str):
    _ensure_session(session_id)
    export_dir = session_store.get_stage_dir(session_id, "export")
    zip_path = export_dir / "stage_e_input.zip"
    if not zip_path.exists():
        raise HTTPException(status_code=404, detail="Generate bundle first")
    return Response(
        content=zip_path.read_bytes(),
        media_type="application/zip",
        headers={
            "Content-Disposition": (
                f'attachment; filename="stage_e_input_{session_id[:8]}.zip"'
            ),
        },
    )
