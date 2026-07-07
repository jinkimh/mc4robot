"""Stage A router: workspace scan, graph/chain/QoS artifact management."""

import asyncio
import json
import os
import signal
import subprocess
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.artifacts.store import session_store
from app.config import settings
from app.models.stage_a import ChainsYaml, QosContract, ScanRequest, StageAResult
from app.stages.a_collector import run_stage_a
from app.ws.manager import log_relay, ws_manager
from app.ws.task_registry import task_registry

router = APIRouter(prefix="/api/session/{session_id}", tags=["stage-a"])
_rqt_graph_procs: dict[str, subprocess.Popen[Any]] = {}
_MAX_TREE_NODES = 5000
_MAX_PREVIEW_BYTES = 200_000


def _resolve_workspace_root(session_id: str) -> Path:
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")

    # Priority 1: explicit workspace path configured for the session
    if meta.workspace_path:
        p = Path(meta.workspace_path).expanduser()
        if p.exists():
            return p.resolve()

    # Priority 2: uploaded workspace under session directory
    ws_root = (session_store.get_session_dir(session_id) / "workspace").resolve()
    if not ws_root.exists():
        raise HTTPException(status_code=404, detail="Workspace not found for session")

    # If only one top-level directory exists, treat it as project root for convenience.
    top_dirs = [d for d in ws_root.iterdir() if d.is_dir()]
    top_files = [f for f in ws_root.iterdir() if f.is_file()]
    if len(top_dirs) == 1 and not top_files:
        return top_dirs[0].resolve()
    return ws_root


def _safe_workspace_path(root: Path, rel_path: str) -> Path:
    p = (root / rel_path).resolve()
    if not str(p).startswith(str(root.resolve())):
        raise HTTPException(status_code=400, detail="Invalid path")
    return p


def _tree_node(
    path: Path,
    root: Path,
    depth: int,
    max_depth: int,
    max_children: int,
    counter: dict[str, int],
) -> dict[str, Any]:
    if counter["n"] >= _MAX_TREE_NODES:
        return {
            "name": path.name,
            "rel_path": str(path.relative_to(root)),
            "kind": "dir" if path.is_dir() else "file",
            "children": [],
            "truncated": True,
        }

    counter["n"] += 1
    rel_path = "" if path == root else str(path.relative_to(root))
    node: dict[str, Any] = {
        "name": path.name if path != root else root.name,
        "rel_path": rel_path,
        "kind": "dir" if path.is_dir() else "file",
    }
    if not path.is_dir() or depth >= max_depth:
        return node

    try:
        entries = sorted(
            list(path.iterdir()),
            key=lambda p: (p.is_file(), p.name.lower()),
        )
    except OSError:
        node["children"] = []
        node["truncated"] = True
        return node

    children = []
    for child in entries[:max_children]:
        # Skip hidden/runtime artifacts for readability.
        if child.name.startswith("."):
            continue
        if child.name in {"build", "install", "log", "node_modules", ".venv", "venv"}:
            continue
        children.append(_tree_node(child, root, depth + 1, max_depth, max_children, counter))

    node["children"] = children
    if len(entries) > max_children:
        node["truncated"] = True
    return node


@router.post("/upload-workspace")
async def upload_workspace(
    session_id: str,
    request: Request,
):
    """폴더 업로드: 브라우저에서 선택한 폴더 전체를 세션 workspace 디렉토리에 저장."""
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")

    # NOTE:
    # Starlette multipart parser defaults to max_files=1000.
    # Raise limits so large ROS workspaces can be uploaded in one shot.
    max_files: int | float = float("inf") if settings.upload_max_files <= 0 else settings.upload_max_files
    max_fields: int | float = float("inf") if settings.upload_max_fields <= 0 else settings.upload_max_fields
    form = await request.form(max_files=max_files, max_fields=max_fields)
    files = [f for f in form.getlist("files") if isinstance(f, StarletteUploadFile)]
    paths_raw = form.get("paths")
    if paths_raw is None:
        raise HTTPException(status_code=400, detail="Missing paths")

    try:
        rel_paths = json.loads(str(paths_raw))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid paths JSON: {exc.msg}") from exc

    if not isinstance(rel_paths, list):
        raise HTTPException(status_code=400, detail="paths must be a JSON list")
    if len(files) != len(rel_paths):
        raise HTTPException(
            status_code=400,
            detail=f"files and paths count mismatch (files={len(files)}, paths={len(rel_paths)})",
        )

    ws_root = session_store.get_session_dir(session_id) / "workspace"
    ws_root.mkdir(parents=True, exist_ok=True)
    ws_root_resolved = ws_root.resolve()

    root_name = rel_paths[0].split("/")[0] if rel_paths else "workspace"

    for file, rel_path in zip(files, rel_paths):
        # 보안: 경로 순회 공격 방지
        target = (ws_root / rel_path).resolve()
        if not str(target).startswith(str(ws_root_resolved)):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        await file.close()

    workspace_path = str(ws_root / root_name)
    session_store.set_workspace_path(session_id, workspace_path)
    return {"workspace_path": workspace_path}


@router.post("/stage-a/scan")
async def scan_workspace(
    session_id: str,
    req: ScanRequest,
):
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")

    queue: asyncio.Queue = asyncio.Queue()

    async def _run():
        relay_task = asyncio.create_task(log_relay(session_id, queue))
        try:
            await run_stage_a(session_id, req, queue)
            session_store.update_stage_status(session_id, "A", "complete")
            await ws_manager.stage_complete(session_id, "A", 0)
        except asyncio.CancelledError:
            session_store.update_stage_status(session_id, "A", "cancelled")
        except Exception as exc:
            await ws_manager.stage_failed(session_id, "A", str(exc))
            session_store.update_stage_status(session_id, "A", "failed", error=str(exc))
        finally:
            await queue.put(None)  # sentinel
            relay_task.cancel()
            try:
                await relay_task
            except asyncio.CancelledError:
                pass
            task_registry.remove(session_id, "A")

    session_store.update_stage_status(session_id, "A", "running")
    task = asyncio.create_task(_run())
    task_registry.register(session_id, "A", task)
    return {"status": "started", "session_id": session_id}


@router.delete("/stage-a/run", status_code=204)
async def cancel_stage_a(session_id: str):
    """Cancel a running Stage A scan."""
    task_registry.cancel(session_id, "A")


@router.post("/stage-a/llm-chains")
async def llm_chain_suggestions(session_id: str):
    """Trigger on-demand LLM chain inference (non-blocking result)."""
    from app.llm.client import llm_engine
    from app.stages.a_collector import llm_suggest_chains

    stage_dir = session_store.get_stage_dir(session_id, "A")
    graph_path = stage_dir / "graph.json"
    if not graph_path.exists():
        raise HTTPException(status_code=400, detail="Run stage-a/scan first")

    graph_json = json.loads(graph_path.read_text())
    suggestions = await llm_suggest_chains(graph_json)
    return [s.model_dump() for s in suggestions]


@router.get("/stage-a/status")
async def stage_a_status(session_id: str):
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")
    stage = meta.stages.get("A")
    if not stage:
        return {"status": "pending"}
    return stage


@router.put("/artifacts/chains.yaml")
async def save_chains(session_id: str, chains: ChainsYaml):
    import yaml
    stage_dir = session_store.get_stage_dir(session_id, "A")
    path = stage_dir / "chains.yaml"
    path.write_text(yaml.dump(chains.model_dump(), allow_unicode=True, sort_keys=False))
    return {"saved": True}


@router.put("/artifacts/qos_contract.yaml")
async def save_qos_contract(session_id: str, contract: QosContract):
    import yaml
    stage_dir = session_store.get_stage_dir(session_id, "A")
    path = stage_dir / "qos_contract.yaml"
    path.write_text(yaml.dump(contract.model_dump(), allow_unicode=True, sort_keys=False))
    return {"saved": True}


@router.get("/workspace/tree")
async def workspace_tree(
    session_id: str,
    max_depth: int = 6,
    max_children: int = 200,
):
    root = _resolve_workspace_root(session_id)
    counter = {"n": 0}
    tree = _tree_node(
        path=root,
        root=root,
        depth=0,
        max_depth=max(1, min(max_depth, 12)),
        max_children=max(10, min(max_children, 500)),
        counter=counter,
    )
    return {
        "root_name": root.name,
        "root_path": str(root),
        "tree": tree,
        "node_count": counter["n"],
    }


@router.get("/workspace/file")
async def workspace_file(session_id: str, rel_path: str):
    root = _resolve_workspace_root(session_id)
    target = _safe_workspace_path(root, rel_path)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    raw = target.read_bytes()
    size = len(raw)
    preview = raw[:_MAX_PREVIEW_BYTES]
    is_binary = b"\x00" in preview
    content = None if is_binary else preview.decode("utf-8", errors="replace")
    return {
        "rel_path": str(target.relative_to(root)),
        "size_bytes": size,
        "is_binary": is_binary,
        "truncated": size > _MAX_PREVIEW_BYTES,
        "content": content,
    }


@router.post("/stage-a/rqt-graph/launch")
async def launch_rqt_graph(session_id: str, ros_domain_id: int = 0):
    """Launch external rqt_graph GUI process for the session."""
    meta = session_store.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Session not found")

    proc = _rqt_graph_procs.get(session_id)
    if proc and proc.poll() is None:
        return {"status": "already_running", "pid": proc.pid}

    env = os.environ.copy()
    env["ROS_DOMAIN_ID"] = str(ros_domain_id)

    # Ensure DISPLAY is set; fall back to :0 if the server has X11 available
    if not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
        # Try :0 as a common default on desktop systems
        env["DISPLAY"] = ":0"

    # Validate that rqt_graph executable is reachable before launching
    try:
        probe = subprocess.run(
            ["ros2", "pkg", "prefix", "rqt_graph"],
            capture_output=True, text=True, timeout=5, env=env,
        )
        if probe.returncode != 0:
            raise HTTPException(status_code=400, detail="rqt_graph 패키지를 찾을 수 없습니다. ros2 환경을 확인하세요.")
    except FileNotFoundError:
        raise HTTPException(status_code=400, detail="ros2 명령을 찾을 수 없습니다. ROS2 환경을 source하세요.")

    import tempfile
    stderr_file = tempfile.NamedTemporaryFile(delete=False, suffix=".rqt_err", mode="w")

    proc = subprocess.Popen(
        ["ros2", "run", "rqt_graph", "rqt_graph"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=stderr_file,
        preexec_fn=os.setsid,
    )
    stderr_file.close()
    _rqt_graph_procs[session_id] = proc

    # Brief wait to detect immediate crash
    await asyncio.sleep(1.5)
    if proc.poll() is not None:
        # Process already exited — read error
        try:
            err_text = Path(stderr_file.name).read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            err_text = ""
        try:
            Path(stderr_file.name).unlink(missing_ok=True)
        except OSError:
            pass
        detail = f"rqt_graph 프로세스가 즉시 종료됨. 오류: {err_text[:300]}" if err_text else "rqt_graph 프로세스가 즉시 종료됨 (DISPLAY 또는 Qt 환경 문제일 수 있음)"
        raise HTTPException(status_code=500, detail=detail)

    return {"status": "started", "pid": proc.pid}


@router.get("/stage-a/rqt-graph/status")
async def rqt_graph_status(session_id: str):
    proc = _rqt_graph_procs.get(session_id)
    if not proc:
        return {"running": False, "pid": None}
    running = proc.poll() is None
    return {"running": running, "pid": proc.pid if running else None}


@router.delete("/stage-a/rqt-graph", status_code=204)
async def stop_rqt_graph(session_id: str):
    proc = _rqt_graph_procs.pop(session_id, None)
    if not proc or proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except ProcessLookupError:
        return
