"""Stage D router: performance test sweep and arrival model."""

import asyncio

from fastapi import APIRouter, HTTPException

from app.artifacts.store import session_store
from app.models.stage_d import RunStageDRequest, SweepPreview, SweepDimension, SweepPreviewRequest
from app.services.context_binding import ensure_session_context
from app.stages.d_planner import run_stage_d, preview_sweep
from app.ws.manager import log_relay, ws_manager
from app.ws.task_registry import task_registry

router = APIRouter(prefix="/api/session/{session_id}", tags=["stage-d"])


@router.post("/stage-d/sweep-preview", response_model=SweepPreview)
async def sweep_preview(session_id: str, req: SweepPreviewRequest = None):
    sweep = req.sweep if req else SweepDimension()
    return preview_sweep(sweep)


@router.post("/stage-d/run")
async def run_calibration(
    session_id: str,
    req: RunStageDRequest,
):
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    ensure_session_context(
        session_id=session_id,
        meta=meta,
        requested_context_id=req.context_id,
        stage_name="Stage D",
    )

    preview = preview_sweep(req.sweep)
    queue: asyncio.Queue = asyncio.Queue()

    async def _run():
        relay_task = asyncio.create_task(log_relay(session_id, queue, "D"))
        try:
            await run_stage_d(session_id, req.sweep, queue)
            session_store.update_stage_status(session_id, "D", "complete")
            await ws_manager.stage_complete(session_id, "D", 0)
        except asyncio.CancelledError:
            session_store.update_stage_status(session_id, "D", "cancelled")
        except Exception as exc:
            await ws_manager.stage_failed(session_id, "D", str(exc))
            session_store.update_stage_status(session_id, "D", "failed", error=str(exc))
        finally:
            await queue.put(None)
            relay_task.cancel()
            try:
                await relay_task
            except asyncio.CancelledError:
                pass
            task_registry.remove(session_id, "D")

    session_store.update_stage_status(session_id, "D", "running")
    task = asyncio.create_task(_run())
    task_registry.register(session_id, "D", task)
    return {
        "status": "started",
        "session_id": session_id,
        "total_experiments": preview.total_combinations,
    }


@router.delete("/stage-d/run", status_code=204)
async def cancel_stage_d(session_id: str):
    """Cancel a running Stage D sweep."""
    task_registry.cancel(session_id, "D")


@router.post("/stage-d/llm-rmw")
async def llm_rmw_recommendation(session_id: str):
    from app.llm.client import llm_engine
    from app.llm.prompts import RMW_SENSITIVITY_SYSTEM, RMW_SENSITIVITY_USER
    from app.llm.parsers import parse_rmw_recommendation
    import json, yaml

    stage_d_dir = session_store.get_stage_dir(session_id, "D")
    rmw_path = stage_d_dir / "rmw_comparison.json"
    chains_path = session_store.get_stage_dir(session_id, "A") / "chains.yaml"

    if not rmw_path.exists():
        raise HTTPException(status_code=400, detail="Run stage-d/run first")

    rmw_data = json.loads(rmw_path.read_text())
    chains = yaml.safe_load(chains_path.read_text()) if chains_path.exists() else {}

    user_msg = RMW_SENSITIVITY_USER.format(
        rmw_table_json=json.dumps(rmw_data, indent=2),
        chains_json=json.dumps(chains, indent=2),
    )
    raw = await llm_engine.complete(RMW_SENSITIVITY_SYSTEM, user_msg)
    return parse_rmw_recommendation(raw)


@router.get("/stage-d/status")
async def stage_d_status(session_id: str):
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    stage = meta.stages.get("D")
    if not stage:
        return {"status": "pending"}
    return stage
