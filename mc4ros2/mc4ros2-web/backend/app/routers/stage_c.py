"""Stage C router: trace analysis, bounding, tasks.yaml."""

import asyncio

from fastapi import APIRouter, HTTPException

from app.artifacts.store import session_store
from app.models.stage_c import RunStageCRequest
from app.services.context_binding import ensure_session_context
from app.stages.c_reducer import run_stage_c
from app.ws.manager import log_relay, ws_manager
from app.ws.task_registry import task_registry

router = APIRouter(prefix="/api/session/{session_id}", tags=["stage-c"])


@router.post("/stage-c/run")
async def run_analysis(
    session_id: str,
    req: RunStageCRequest,
):
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    if not list((session_store.get_stage_dir(session_id, "B")).glob("*/trace")):
        raise HTTPException(status_code=400, detail="Complete Stage B first")
    ensure_session_context(
        session_id=session_id,
        meta=meta,
        requested_context_id=req.context_id,
        stage_name="Stage C",
    )

    queue: asyncio.Queue = asyncio.Queue()

    async def _run():
        relay_task = asyncio.create_task(log_relay(session_id, queue, "C"))
        try:
            await run_stage_c(session_id, req.bounding_policy, queue)
            session_store.update_stage_status(session_id, "C", "complete")
            await ws_manager.stage_complete(session_id, "C", 0)
        except asyncio.CancelledError:
            session_store.update_stage_status(session_id, "C", "cancelled")
        except Exception as exc:
            await ws_manager.stage_failed(session_id, "C", str(exc))
            session_store.update_stage_status(session_id, "C", "failed", error=str(exc))
        finally:
            await queue.put(None)
            relay_task.cancel()
            try:
                await relay_task
            except asyncio.CancelledError:
                pass
            task_registry.remove(session_id, "C")

    session_store.update_stage_status(session_id, "C", "running")
    task = asyncio.create_task(_run())
    task_registry.register(session_id, "C", task)
    return {"status": "started", "session_id": session_id}


@router.delete("/stage-c/run", status_code=204)
async def cancel_stage_c(session_id: str):
    """Cancel a running Stage C analysis."""
    task_registry.cancel(session_id, "C")


@router.post("/stage-c/llm-policy")
async def llm_policy_recommendation(session_id: str):
    from app.stages.c_reducer import build_stats_summary
    from app.llm.client import llm_engine
    from app.llm.prompts import BOUNDING_POLICY_SYSTEM, BOUNDING_POLICY_USER
    from app.llm.parsers import parse_policy_recommendation
    import json

    stage_c_dir = session_store.get_stage_dir(session_id, "C")
    stats_path = stage_c_dir / "callback_stats.json"
    chains_path = session_store.get_stage_dir(session_id, "A") / "chains.yaml"

    if not stats_path.exists():
        raise HTTPException(status_code=400, detail="Run stage-c/run first")

    stats = json.loads(stats_path.read_text())
    import yaml
    chains = yaml.safe_load(chains_path.read_text())

    user_msg = BOUNDING_POLICY_USER.format(
        stats_json=json.dumps(stats, indent=2),
        deadlines_json=json.dumps(
            {c["id"]: c["deadline_ms"] for c in chains.get("chains", [])}, indent=2
        ),
    )
    raw = await llm_engine.complete(BOUNDING_POLICY_SYSTEM, user_msg)
    recommendation = parse_policy_recommendation(raw)
    return recommendation


@router.get("/stage-c/distributions")
async def get_distributions(session_id: str):
    import json
    stage_c_dir = session_store.get_stage_dir(session_id, "C")
    dist_path = stage_c_dir / "distributions.json"
    if not dist_path.exists():
        raise HTTPException(status_code=404, detail="No distribution data yet")
    return json.loads(dist_path.read_text())


@router.get("/stage-c/status")
async def stage_c_status(session_id: str):
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    stage = meta.stages.get("C")
    return stage if stage else {"status": "pending"}
