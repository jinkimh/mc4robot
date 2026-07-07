"""Stage A — Workspace scan, graph construction, chain inference."""

from __future__ import annotations

import ast
import asyncio
import json
import logging
import os
import platform
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Optional

import yaml

from app.artifacts.store import session_store
from app.llm.client import llm_engine
from app.llm.parsers import parse_chain_suggestions
from app.llm.prompts import CHAIN_INFERENCE_SYSTEM, CHAIN_INFERENCE_USER
from app.models.stage_a import (
    ChainDef,
    ChainsYaml,
    GraphJson,
    NodeInfo,
    QosContract,
    QosContractEntry,
    QosSettings,
    ScanRequest,
    StageAResult,
    TopicInfo,
    TriggerDef,
)

log = logging.getLogger(__name__)

# ─── Security: workspace path boundary check ─────────────────────────────────

def _safe_path(candidate: Path, root: Path) -> Path:
    """Resolve and verify path is within root. Raises ValueError if not."""
    resolved = candidate.resolve()
    root_resolved = root.resolve()
    if not str(resolved).startswith(str(root_resolved)):
        raise ValueError(f"Path {resolved} escapes workspace root {root_resolved}")
    return resolved


# ─── Package discovery ───────────────────────────────────────────────────────

def scan_packages(ws_path: Path) -> list[dict]:
    """Walk workspace for ROS2 packages (package.xml presence)."""
    packages = []
    for pkg_xml in ws_path.rglob("package.xml"):
        # Skip hidden/build dirs only inside the provided workspace boundary.
        # Absolute paths may include hidden parents (e.g., ~/.mc4ros2/sessions/...),
        # which should not exclude all packages.
        parts = pkg_xml.relative_to(ws_path).parts
        if any(p.startswith(".") or p in ("build", "install", "log") for p in parts):
            continue
        try:
            tree = ET.parse(pkg_xml)
            name = tree.findtext("name") or pkg_xml.parent.name
        except ET.ParseError:
            name = pkg_xml.parent.name
        packages.append({
            "name": name,
            "path": str(pkg_xml.parent),
            "pkg_xml": str(pkg_xml),
        })
    return packages


# ─── Static launch file parsing ──────────────────────────────────────────────

_AST_UNKNOWN = object()
_TOPIC_KEY_SKIP_HINTS = ("file", "path", "dir", "yaml", "config", "rviz", "description")
_TOPIC_PUB_HINTS = ("pub", "publish", "output", "tx", "cmd")
_TOPIC_SUB_HINTS = ("sub", "subscribe", "input", "rx")


def _ast_to_value(node: ast.AST) -> Any:
    """Best-effort AST value extraction that keeps parseable parts."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        items = []
        for elt in node.elts:
            val = _ast_to_value(elt)
            if val is not _AST_UNKNOWN:
                items.append(val)
        return items
    if isinstance(node, ast.Dict):
        out: dict[str, Any] = {}
        for k, v in zip(node.keys, node.values):
            key = _ast_to_value(k) if k is not None else _AST_UNKNOWN
            val = _ast_to_value(v)
            if isinstance(key, str) and val is not _AST_UNKNOWN:
                out[key] = val
        return out
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        val = _ast_to_value(node.operand)
        if isinstance(val, (int, float)):
            return -val
    return _AST_UNKNOWN


def _normalize_topic_name(topic: str) -> str:
    t = topic.strip()
    if not t:
        return ""
    if t.startswith("~"):
        t = t[1:]
    if t and not t.startswith("/"):
        t = f"/{t}"
    return t


def _looks_like_topic_value(value: str) -> bool:
    v = value.strip()
    if not v:
        return False
    if any(v.endswith(ext) for ext in (".yaml", ".yml", ".json", ".rviz", ".xacro", ".xml", ".csv", ".txt", ".so")):
        return False
    if v.startswith(("/home/", "/opt/", "/usr/", "./", "../")):
        return False
    if " " in v or "://" in v or "$(" in v:
        return False
    return True


def _collect_topic_hints(obj: Any) -> tuple[set[str], set[str]]:
    """Infer pub/sub topic hints from launch parameters/remappings-like objects."""
    pubs: set[str] = set()
    subs: set[str] = set()

    if isinstance(obj, dict):
        for key, value in obj.items():
            k = key.lower()
            if "topic" in k and not any(skip in k for skip in _TOPIC_KEY_SKIP_HINTS):
                candidates: list[str] = []
                if isinstance(value, str) and _looks_like_topic_value(value):
                    candidates.append(_normalize_topic_name(value))
                elif isinstance(value, list):
                    for item in value:
                        if isinstance(item, str) and _looks_like_topic_value(item):
                            candidates.append(_normalize_topic_name(item))
                if candidates:
                    if any(h in k for h in _TOPIC_PUB_HINTS):
                        pubs.update(candidates)
                    elif any(h in k for h in _TOPIC_SUB_HINTS):
                        subs.update(candidates)
                    else:
                        # Unknown direction: keep both so static graph still shows connectivity.
                        pubs.update(candidates)
                        subs.update(candidates)
            p2, s2 = _collect_topic_hints(value)
            pubs.update(p2)
            subs.update(s2)
    elif isinstance(obj, list):
        for item in obj:
            p2, s2 = _collect_topic_hints(item)
            pubs.update(p2)
            subs.update(s2)
    return pubs, subs


def _collect_remap_hints(remappings: Any) -> tuple[set[str], set[str]]:
    pubs: set[str] = set()
    subs: set[str] = set()
    if not isinstance(remappings, list):
        return pubs, subs
    for item in remappings:
        if not isinstance(item, list) or len(item) != 2:
            continue
        dst = item[1]
        if isinstance(dst, str) and _looks_like_topic_value(dst):
            topic = _normalize_topic_name(dst)
            pubs.add(topic)
            subs.add(topic)
    return pubs, subs


def _extract_launch_topic_hints(kwargs: dict[str, Any]) -> tuple[list[str], list[str]]:
    pub_hints: set[str] = set()
    sub_hints: set[str] = set()

    p_params, s_params = _collect_topic_hints(kwargs.get("parameters", []))
    p_remap, s_remap = _collect_remap_hints(kwargs.get("remappings", []))
    pub_hints.update(p_params)
    sub_hints.update(s_params)

    # Remaps identify the final topic name but not the node's direction.
    # If parameters already gave a direction for that topic, preserve it
    # instead of adding both pub/sub edges and creating self-loop graph noise.
    directed_topics = p_params | s_params
    pub_hints.update(topic for topic in p_remap if topic not in directed_topics)
    sub_hints.update(topic for topic in s_remap if topic not in directed_topics)
    return sorted(pub_hints), sorted(sub_hints)


def _extract_nodes_from_py(launch_path: Path) -> list[dict]:
    """Safely parse a .launch.py using AST (no exec)."""
    try:
        source = launch_path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source)
    except (SyntaxError, OSError):
        return []

    nodes = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func_name = ""
        if isinstance(node.func, ast.Name):
            func_name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            func_name = node.func.attr
        if func_name not in ("Node", "ComposableNode"):
            continue
        kwargs: dict[str, Any] = {}
        for kw in node.keywords:
            if kw.arg is None:
                continue
            val = _ast_to_value(kw.value)
            if val is _AST_UNKNOWN:
                continue
            kwargs[kw.arg] = val
        pub_hints, sub_hints = _extract_launch_topic_hints(kwargs)
        kwargs["_launch_pub_topics"] = pub_hints
        kwargs["_launch_sub_topics"] = sub_hints
        if "package" in kwargs or "executable" in kwargs:
            nodes.append(kwargs)
    return nodes


def _extract_nodes_from_xml(launch_path: Path) -> list[dict]:
    """Parse a .launch.xml file for node definitions (basic <node> elements)."""
    try:
        tree = ET.parse(str(launch_path))
        root = tree.getroot()
    except ET.ParseError:
        return []

    nodes = []
    for node_elem in root.iter("node"):
        pkg = node_elem.get("pkg", "")
        exec_name = node_elem.get("exec", node_elem.get("type", ""))
        name = node_elem.get("name", exec_name)
        ns = node_elem.get("namespace", node_elem.get("ns", "/"))

        pub_topics: set[str] = set()
        sub_topics: set[str] = set()
        for remap in node_elem.findall("remap"):
            to_val = remap.get("to", "")
            if to_val and _looks_like_topic_value(to_val):
                t = _normalize_topic_name(to_val)
                pub_topics.add(t)
                sub_topics.add(t)
        for param in node_elem.findall("param"):
            pname = (param.get("name") or "").lower()
            pval = param.get("value", "")
            if "topic" in pname and pval and _looks_like_topic_value(pval):
                t = _normalize_topic_name(pval)
                if any(h in pname for h in _TOPIC_PUB_HINTS):
                    pub_topics.add(t)
                elif any(h in pname for h in _TOPIC_SUB_HINTS):
                    sub_topics.add(t)
                else:
                    pub_topics.add(t)
                    sub_topics.add(t)

        if pkg or exec_name:
            nodes.append({
                "package": pkg,
                "executable": exec_name,
                "name": name,
                "namespace": ns,
                "_launch_pub_topics": sorted(pub_topics),
                "_launch_sub_topics": sorted(sub_topics),
                "_source_pkg": pkg,
            })
    return nodes


def parse_launch_files(packages: list[dict]) -> list[dict]:
    """Parse all .launch.py/.launch.xml files for node definitions."""
    all_nodes = []
    for pkg in packages:
        pkg_path = Path(pkg["path"])
        for launch_file in pkg_path.rglob("*.launch.py"):
            ns_nodes = _extract_nodes_from_py(launch_file)
            for n in ns_nodes:
                n.setdefault("_source_pkg", pkg["name"])
            all_nodes.extend(ns_nodes)
        # XML launch support
        for launch_file in pkg_path.rglob("*.launch.xml"):
            ns_nodes = _extract_nodes_from_xml(launch_file)
            for n in ns_nodes:
                n.setdefault("_source_pkg", pkg["name"])
            all_nodes.extend(ns_nodes)
    return all_nodes


# ─── Source code callback scanning ───────────────────────────────────────────

_CALLBACK_CREATORS = {
    "create_subscription": "subscription",
    "create_publisher": "publisher",
    "create_timer": "timer",
    "create_service": "service",
    "create_client": "client",
}

_EXECUTOR_TYPES = {
    "SingleThreadedExecutor": "single_threaded",
    "MultiThreadedExecutor": "multi_threaded",
    "StaticSingleThreadedExecutor": "static_single_threaded",
}

_CALLBACK_GROUP_TYPES = {
    "MutuallyExclusiveCallbackGroup": "MutuallyExclusive",
    "ReentrantCallbackGroup": "Reentrant",
}


_CPP_TOPIC_PATTERNS: dict[str, re.Pattern[str]] = {
    "publisher": re.compile(r"create_publisher\s*<[^>]+>\s*\(\s*\"([^\"]+)\""),
    "subscription": re.compile(r"create_subscription\s*<[^>]+>\s*\(\s*\"([^\"]+)\""),
    "service": re.compile(r"create_service\s*<[^>]+>\s*\(\s*\"([^\"]+)\""),
    "client": re.compile(r"create_client\s*<[^>]+>\s*\(\s*\"([^\"]+)\""),
}


def _line_no_from_offset(source: str, offset: int) -> int:
    return source.count("\n", 0, offset) + 1


def _extract_callback_group_type(call_node: ast.Call) -> Optional[str]:
    """Best-effort extraction of callback_group type from a create_* call."""
    for kw in call_node.keywords:
        if kw.arg == "callback_group":
            # Value is typically a Name or Attribute referencing the group variable
            if isinstance(kw.value, ast.Name):
                return kw.value.id  # e.g., variable name
    return None


def parse_python_callbacks(packages: list[dict]) -> list[dict]:
    """Scan Python source files for ROS2 callback registrations and callback_group usage."""
    callbacks = []
    for pkg in packages:
        for py_file in Path(pkg["path"]).rglob("*.py"):
            # Skip test files and launch files
            if "test" in py_file.parts or py_file.suffix == ".launch.py":
                continue
            try:
                source = py_file.read_text(encoding="utf-8", errors="replace")
                tree = ast.parse(source)
            except (SyntaxError, OSError):
                continue

            # First pass: find callback group assignments (e.g., self.cb_group = MutuallyExclusiveCallbackGroup())
            cb_group_vars: dict[str, str] = {}  # var_name -> group_type
            for node in ast.walk(tree):
                if not isinstance(node, ast.Assign):
                    continue
                if not isinstance(node.value, ast.Call):
                    continue
                func = node.value.func
                func_name = ""
                if isinstance(func, ast.Name):
                    func_name = func.id
                elif isinstance(func, ast.Attribute):
                    func_name = func.attr
                cg_type = _CALLBACK_GROUP_TYPES.get(func_name)
                if not cg_type:
                    continue
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        cb_group_vars[target.id] = cg_type
                    elif isinstance(target, ast.Attribute):
                        cb_group_vars[target.attr] = cg_type

            # Second pass: find callback registrations
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func_name = ""
                if isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                elif isinstance(node.func, ast.Name):
                    func_name = node.func.id

                cb_type = _CALLBACK_CREATORS.get(func_name)
                if not cb_type:
                    continue

                # Extract topic/service name from common ROS2 API positions.
                topic = None
                arg_index = 1 if cb_type in ("publisher", "subscription", "service", "client") else 0
                if len(node.args) > arg_index:
                    try:
                        topic = ast.literal_eval(node.args[arg_index])
                    except (ValueError, TypeError):
                        pass
                for kw in node.keywords:
                    if kw.arg in ("topic", "topic_name", "service_name", "srv_name", "name"):
                        try:
                            topic = ast.literal_eval(kw.value)
                        except (ValueError, TypeError):
                            pass

                # Extract callback_group reference
                callback_group = None
                cb_group_ref = _extract_callback_group_type(node)
                if cb_group_ref:
                    callback_group = cb_group_vars.get(cb_group_ref)

                callbacks.append({
                    "type": cb_type,
                    "topic": _normalize_topic_name(topic) if isinstance(topic, str) else topic,
                    "package": pkg["name"],
                    "file": str(py_file),
                    "line": node.lineno,
                    "lang": "py",
                    "callback_group": callback_group,
                })
    return callbacks


def parse_cpp_callbacks(packages: list[dict]) -> list[dict]:
    """Scan C/C++ source files for common rclcpp callback registrations."""
    callbacks: list[dict] = []
    exts = (".cpp", ".cc", ".cxx", ".hpp", ".hh", ".h")
    for pkg in packages:
        pkg_path = Path(pkg["path"])
        for src in pkg_path.rglob("*"):
            if not src.is_file() or src.suffix.lower() not in exts:
                continue
            if "test" in src.parts or "build" in src.parts or "install" in src.parts:
                continue
            try:
                source = src.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            for cb_type, pattern in _CPP_TOPIC_PATTERNS.items():
                for m in pattern.finditer(source):
                    topic = _normalize_topic_name(m.group(1))
                    if not topic:
                        continue
                    callbacks.append({
                        "type": cb_type,
                        "topic": topic,
                        "package": pkg["name"],
                        "file": str(src),
                        "line": _line_no_from_offset(source, m.start()),
                        "lang": "cpp",
                    })
    return callbacks


def parse_source_callbacks(packages: list[dict], include_cpp: bool = False) -> list[dict]:
    """Scan source files for ROS2 callback registrations (Python + optional C++)."""
    callbacks = parse_python_callbacks(packages)
    if include_cpp:
        callbacks.extend(parse_cpp_callbacks(packages))
    return callbacks


# ─── ROS2 runtime CLI queries ────────────────────────────────────────────────

async def _ros2_cmd(args: list[str], timeout: int = 15) -> Optional[str]:
    """Run a ros2 CLI command and return stdout, or None on failure."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "ros2", *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        if proc.returncode == 0:
            return stdout.decode(errors="replace")
        return None
    except (asyncio.TimeoutError, FileNotFoundError, OSError):
        return None


async def _parse_topic_qos(topic_info_output: str) -> QosSettings:
    """Parse `ros2 topic info -v` output into QosSettings."""
    qos = QosSettings()
    in_qos = False
    for line in topic_info_output.splitlines():
        stripped = line.strip()
        if "QoS profile:" in stripped:
            in_qos = True
            continue
        if not in_qos:
            continue
        # A blank line or a non-indented line signals end of QoS block
        if stripped and not line.startswith(" ") and ":" not in stripped:
            in_qos = False
            continue
        if stripped.startswith("Reliability:"):
            qos.reliability = stripped.split(":", 1)[1].strip().upper()
        elif stripped.startswith("Durability:"):
            qos.durability = stripped.split(":", 1)[1].strip().upper()
        elif stripped.startswith("History (Depth):"):
            m = re.search(r'\((\d+)\)', stripped)
            if m:
                qos.depth = int(m.group(1))
        elif stripped.startswith("Deadline:"):
            val = stripped.split(":", 1)[1].strip()
            if val not in ("Infinite", ""):
                # ROS2 reports deadline in nanoseconds when finite
                try:
                    qos.deadline_ms = float(val) / 1_000_000.0
                except ValueError:
                    pass
        elif stripped.startswith("Lifespan:"):
            val = stripped.split(":", 1)[1].strip()
            if val not in ("Infinite", ""):
                try:
                    qos.lifespan_ms = float(val) / 1_000_000.0
                except ValueError:
                    pass
    return qos


async def query_topic_qos(topic_name: str, timeout: int = 8) -> Optional[QosSettings]:
    """Query QoS settings for a single topic via `ros2 topic info -v`."""
    out = await _ros2_cmd(["topic", "info", "-v", topic_name], timeout=timeout)
    if not out:
        return None
    return await _parse_topic_qos(out)


async def query_node_info(node_name: str, timeout: int = 8) -> dict:
    """Query executor and callback_group info via `ros2 node info <node>`."""
    out = await _ros2_cmd(["node", "info", node_name], timeout=timeout)
    info: dict = {"executor": "unknown", "callback_groups": []}
    if not out:
        return info
    for line in out.splitlines():
        stripped = line.strip()
        if "SingleThreadedExecutor" in stripped:
            info["executor"] = "single_threaded"
        elif "MultiThreadedExecutor" in stripped:
            info["executor"] = "multi_threaded"
        elif "StaticSingleThreadedExecutor" in stripped:
            info["executor"] = "static_single_threaded"
        if "MutuallyExclusiveCallbackGroup" in stripped:
            if "MutuallyExclusive" not in info["callback_groups"]:
                info["callback_groups"].append("MutuallyExclusive")
        if "ReentrantCallbackGroup" in stripped:
            if "Reentrant" not in info["callback_groups"]:
                info["callback_groups"].append("Reentrant")
    return info


async def query_ros2_runtime(ros_domain_id: int = 0) -> Optional[dict]:
    """Query live ROS2 system for nodes/topics/QoS. Returns None if ROS2 not running."""
    nodes_out = await _ros2_cmd(["node", "list"])
    if not nodes_out:
        return None

    node_names = [n.strip() for n in nodes_out.splitlines() if n.strip()]
    topics_out = await _ros2_cmd(["topic", "list", "-t"])
    topic_lines = [t.strip() for t in (topics_out or "").splitlines() if t.strip()]

    # Parse basic topic info first
    basic_topics: list[dict] = []
    for line in topic_lines:
        # Format: "/topic [msg/Type]"
        parts = line.split(" [")
        name = parts[0].strip()
        msg_type = parts[1].rstrip("]") if len(parts) > 1 else ""
        basic_topics.append({"name": name, "type": msg_type})

    # Query QoS for all topics in parallel (limit to first 30 to avoid timeout)
    topics_to_query = basic_topics[:30]
    qos_results = await asyncio.gather(
        *[query_topic_qos(t["name"]) for t in topics_to_query],
        return_exceptions=True,
    )

    runtime_topics: list[dict] = []
    for topic, qos_result in zip(topics_to_query, qos_results):
        qos_dict: dict = {}
        if isinstance(qos_result, QosSettings):
            qos_dict = qos_result.model_dump()
        runtime_topics.append({
            "name": topic["name"],
            "type": topic["type"],
            "publishers": [],
            "subscribers": [],
            "qos": qos_dict,
        })
    # Append any remaining topics without QoS
    for topic in basic_topics[30:]:
        runtime_topics.append({"name": topic["name"], "type": topic["type"],
                                "publishers": [], "subscribers": [], "qos": {}})

    # Query node info in parallel (limit to first 20 nodes)
    nodes_to_query = node_names[:20]
    node_info_results = await asyncio.gather(
        *[query_node_info(n) for n in nodes_to_query],
        return_exceptions=True,
    )
    node_infos: dict[str, dict] = {}
    for node_name, info in zip(nodes_to_query, node_info_results):
        if isinstance(info, dict):
            node_infos[node_name] = info

    return {"nodes": node_names, "topics": runtime_topics, "node_infos": node_infos}


# ─── Graph construction ───────────────────────────────────────────────────────

def build_graph(
    launch_nodes: list[dict],
    callbacks: list[dict],
    runtime: Optional[dict],
) -> GraphJson:
    """Merge static and (optional) runtime data into GraphJson."""
    node_map: dict[str, NodeInfo] = {}
    pub_topics: dict[str, list[str]] = {}   # topic -> publisher node IDs
    sub_topics: dict[str, list[str]] = {}   # topic -> subscriber node IDs
    package_node_ids: dict[str, list[str]] = {}

    # From launch files
    for n in launch_nodes:
        node_id = n.get("name") or n.get("executable") or f"node_{len(node_map)}"
        if node_id not in node_map:
            exec_name = str(n.get("executable", "")) or node_id.split("/")[-1] or node_id
            node_map[node_id] = NodeInfo(
                id=node_id,
                package=str(n.get("package", "")),
                executable=exec_name,
                namespace=str(n.get("namespace", "/")),
            )
        else:
            # Preserve previously accumulated topic links when the same node
            # appears in multiple launch files.
            info = node_map[node_id]
            if not info.package:
                info.package = str(n.get("package", ""))
            if not info.executable:
                info.executable = str(n.get("executable", ""))
            if info.namespace in ("", "/"):
                info.namespace = str(n.get("namespace", "/"))
        pkg = str(n.get("package", ""))
        if pkg:
            package_node_ids.setdefault(pkg, [])
            if node_id not in package_node_ids[pkg]:
                package_node_ids[pkg].append(node_id)
        # Launch parameter/remap hints for static connectivity
        for topic in n.get("_launch_pub_topics", []):
            if topic not in pub_topics:
                pub_topics[topic] = []
            if node_id not in pub_topics[topic]:
                pub_topics[topic].append(node_id)
            if topic not in node_map[node_id].publishers:
                node_map[node_id].publishers.append(topic)
        for topic in n.get("_launch_sub_topics", []):
            if topic not in sub_topics:
                sub_topics[topic] = []
            if node_id not in sub_topics[topic]:
                sub_topics[topic].append(node_id)
            if topic not in node_map[node_id].subscribers:
                node_map[node_id].subscribers.append(topic)

    # From callbacks (enrich or add nodes)

    for cb in callbacks:
        topic = cb.get("topic")
        pkg = cb.get("package", "")
        if not topic:
            continue
        if isinstance(topic, str):
            topic = _normalize_topic_name(topic)
        # Prefer the launch node for this package; only create a package
        # fallback when there is no static launch node to enrich.
        matching_launch_nodes = package_node_ids.get(pkg, [])
        node_id = matching_launch_nodes[0] if len(matching_launch_nodes) == 1 else (pkg or "unknown")
        if node_id not in node_map:
            # Use package name as executable label so the node box is not blank
            node_map[node_id] = NodeInfo(id=node_id, package=pkg, executable=pkg or node_id)

        if cb["type"] == "publisher":
            pub_topics.setdefault(topic, [])
            if node_id not in pub_topics[topic]:
                pub_topics[topic].append(node_id)
            if topic not in node_map[node_id].publishers:
                node_map[node_id].publishers.append(topic)
        elif cb["type"] == "subscription":
            sub_topics.setdefault(topic, [])
            if node_id not in sub_topics[topic]:
                sub_topics[topic].append(node_id)
            if topic not in node_map[node_id].subscribers:
                node_map[node_id].subscribers.append(topic)

        # Accumulate callback_group types
        cb_group = cb.get("callback_group")
        if cb_group and cb_group not in node_map[node_id].callback_groups:
            node_map[node_id].callback_groups.append(cb_group)

    # Build topic list
    all_topic_names = set(pub_topics) | set(sub_topics)
    topics: list[TopicInfo] = []
    for tname in sorted(all_topic_names):
        topics.append(TopicInfo(
            name=tname,
            type="",
            publishers=pub_topics.get(tname, []),
            subscribers=sub_topics.get(tname, []),
        ))

    # Merge runtime topic info (QoS, message types)
    if runtime:
        rt_topic_map = {t["name"]: t for t in runtime.get("topics", [])}
        for t in topics:
            if t.name in rt_topic_map:
                rt = rt_topic_map[t.name]
                t.type = rt.get("type", t.type)
                # Apply QoS from runtime query
                qos_dict = rt.get("qos", {})
                if qos_dict:
                    t.qos = QosSettings(**{k: v for k, v in qos_dict.items() if v is not None})

        # Merge node info (executor, callback_groups)
        node_infos = runtime.get("node_infos", {})
        for node_id, info in node_infos.items():
            node_short = node_id.split("/")[-1]
            for nid, ninfo in node_map.items():
                if nid == node_id or nid == node_short or ninfo.id == node_short:
                    if info.get("executor") and info["executor"] != "unknown":
                        ninfo.executor = info["executor"]
                    if info.get("callback_groups"):
                        ninfo.callback_groups = info["callback_groups"]

    # Final pass: ensure no node has a blank executable (prevents empty graph boxes)
    for ninfo in node_map.values():
        if not ninfo.executable:
            ninfo.executable = ninfo.id.split("/")[-1] or ninfo.id

    return GraphJson(
        nodes=list(node_map.values()),
        topics=topics,
        meta={
            "ros_distro": os.environ.get("ROS_DISTRO", "unknown"),
            "rmw": os.environ.get("RMW_IMPLEMENTATION", "unknown"),
            "platform": platform.system(),
        },
    )


# ─── Chain inference ─────────────────────────────────────────────────────────

_SENSOR_KEYWORDS = ("/scan", "/lidar", "/camera", "/imu", "/gps", "/image", "/pointcloud", "/radar")
_ACTUATOR_KEYWORDS = ("/cmd_vel", "/control", "/cmd", "/motor", "/steering", "/throttle", "/safety")


def infer_chains(graph: GraphJson) -> list[ChainDef]:
    """BFS-based sensor→actuator chain inference, Top-5 candidates."""
    # Build adjacency: publisher node → topics → subscriber nodes
    pub_map: dict[str, list[str]] = {}   # node → topics published
    sub_map: dict[str, list[str]] = {}   # node → topics subscribed

    for t in graph.topics:
        for pub in t.publishers:
            pub_map.setdefault(pub, []).append(t.name)
        for sub in t.subscribers:
            sub_map.setdefault(sub, []).append(t.name)

    # Identify source nodes (publish sensor-like topics or have no input topics)
    source_topics = [
        t.name for t in graph.topics
        if any(k in t.name.lower() for k in _SENSOR_KEYWORDS)
    ]

    # BFS from each source topic's publisher to sink actuator topics
    candidates: list[ChainDef] = []

    def append_topic_once(path_topics: list[str], topic: str) -> list[str]:
        if path_topics and path_topics[-1] == topic:
            return path_topics[:]
        return path_topics + [topic]

    for src_topic in source_topics:
        src_topic_obj = next((t for t in graph.topics if t.name == src_topic), None)
        if not src_topic_obj:
            continue
        for start_node in src_topic_obj.publishers:
            # BFS
            queue: list[tuple[list[str], list[str]]] = [([start_node], [src_topic])]
            visited_nodes: set[str] = {start_node}
            while queue:
                path_nodes, path_topics = queue.pop(0)
                curr_node = path_nodes[-1]

                # Check if any published topic is actuator-like
                for pub_topic in pub_map.get(curr_node, []):
                    if any(k in pub_topic.lower() for k in _ACTUATOR_KEYWORDS):
                        chain_id = f"chain_{len(candidates)+1}"
                        candidates.append(ChainDef(
                            id=chain_id,
                            name=f"{src_topic.split('/')[-1]} → {pub_topic.split('/')[-1]}",
                            nodes=path_nodes[:],
                            topics=append_topic_once(path_topics, pub_topic),
                            trigger=TriggerDef(type="periodic"),
                            deadline_ms=100.0,
                            rationale=f"자동 추론: {src_topic} → {pub_topic} (BFS 경로 깊이 {len(path_nodes)})",
                            source="auto",
                        ))
                        if len(candidates) >= 5:
                            return candidates

                # Continue BFS (depth ≤ 6)
                if len(path_nodes) >= 6:
                    continue
                for pub_topic in pub_map.get(curr_node, []):
                    topic_obj = next((t for t in graph.topics if t.name == pub_topic), None)
                    if not topic_obj:
                        continue
                    for next_node in topic_obj.subscribers:
                        if next_node not in visited_nodes:
                            visited_nodes.add(next_node)
                            queue.append(
                                (path_nodes + [next_node], append_topic_once(path_topics, pub_topic))
                            )
    return candidates


# ─── LLM chain suggestion ────────────────────────────────────────────────────

async def llm_suggest_chains(graph_json: dict) -> list[ChainDef]:
    """Call Claude to suggest RT-critical chains from the graph."""
    if not llm_engine.enabled:
        return []
    try:
        # Truncate graph to avoid token overflow
        compact = {
            "nodes": [{"id": n["id"], "pkg": n.get("package", "")} for n in graph_json.get("nodes", [])[:50]],
            "topics": [
                {"name": t["name"], "type": t.get("type", ""), "pub": t.get("publishers", []), "sub": t.get("subscribers", [])}
                for t in graph_json.get("topics", [])[:80]
            ],
        }
        user_msg = CHAIN_INFERENCE_USER.format(graph_json=json.dumps(compact, ensure_ascii=False))
        raw = await llm_engine.complete(CHAIN_INFERENCE_SYSTEM, user_msg)
        return parse_chain_suggestions(raw)
    except Exception as exc:
        log.warning("LLM chain suggestion failed: %s", exc)
        return []


# ─── QoS contract extraction ─────────────────────────────────────────────────

def extract_qos_contract(graph: GraphJson, chains: ChainsYaml) -> QosContract:
    """Extract QoS settings for all topics in the confirmed chains."""
    chain_topics = set()
    for chain in chains.chains:
        chain_topics.update(chain.topics)

    contracts: list[QosContractEntry] = []
    topic_map = {t.name: t for t in graph.topics}
    for tname in sorted(chain_topics):
        t = topic_map.get(tname)
        qos = t.qos if t else QosSettings()
        contracts.append(QosContractEntry(
            topic=tname,
            reliability=qos.reliability,
            durability=qos.durability,
            depth=qos.depth,
            deadline_ms=qos.deadline_ms,
            lifespan_ms=qos.lifespan_ms,
        ))

    return QosContract(
        version="1.0",
        contracts=contracts,
        analysis_scope={
            "chains": [c.id for c in chains.chains],
            "rmw": os.environ.get("RMW_IMPLEMENTATION", "rmw_cyclonedds_cpp"),
            "executor_model": "single_threaded",
        },
    )


# ─── Main entry point ────────────────────────────────────────────────────────

async def run_stage_a(
    session_id: str,
    req: ScanRequest,
    queue: asyncio.Queue,
) -> StageAResult:
    ws_path = Path(req.workspace_path)
    if not ws_path.exists():
        raise FileNotFoundError(f"Workspace path not found: {ws_path}")

    stage_dir = session_store.get_stage_dir(session_id, "A")

    async def emit(msg: str, level: str = "info") -> None:
        import time
        await queue.put({"type": "log", "level": level, "msg": msg, "ts": int(time.time() * 1000)})

    await emit(f"워크스페이스 스캔 시작: {ws_path}")
    await queue.put({"type": "progress", "stage": "A", "pct": 5})

    # 1. Package discovery
    packages = await asyncio.to_thread(scan_packages, ws_path)
    await emit(f"패키지 발견: {len(packages)}개")
    await queue.put({"type": "progress", "stage": "A", "pct": 20})

    # 2. Static launch file parse
    launch_nodes = await asyncio.to_thread(parse_launch_files, packages)
    await emit(f"launch 파일 노드 파싱: {len(launch_nodes)}개")
    await queue.put({"type": "progress", "stage": "A", "pct": 35})

    # 3. Source callback scan (Python + optional C++)
    callbacks = await asyncio.to_thread(parse_source_callbacks, packages, req.include_cpp_scan)
    py_count = sum(1 for c in callbacks if c.get("lang") == "py")
    cpp_count = sum(1 for c in callbacks if c.get("lang") == "cpp")
    cpp_msg = f", C++ {cpp_count}개" if req.include_cpp_scan else ""
    await emit(f"콜백 파싱: Python {py_count}개{cpp_msg} (총 {len(callbacks)}개)")
    await queue.put({"type": "progress", "stage": "A", "pct": 50})

    # 4. Runtime ROS2 CLI query (optional)
    runtime = None
    if req.use_runtime:
        await emit("ROS2 런타임 쿼리 시도...")
        runtime = await query_ros2_runtime(req.ros_domain_id)
        if runtime:
            await emit(f"런타임 노드 발견: {len(runtime['nodes'])}개")
        else:
            await emit("ROS2 런타임 없음 — 정적 분석만 사용", level="warn")
    await queue.put({"type": "progress", "stage": "A", "pct": 65})

    # 5. Build graph
    graph = await asyncio.to_thread(build_graph, launch_nodes, callbacks, runtime)
    await emit(f"그래프 생성: 노드 {len(graph.nodes)}개, 토픽 {len(graph.topics)}개")

    # 6. Chain inference
    auto_candidates = await asyncio.to_thread(infer_chains, graph)
    await emit(f"체인 후보 자동 추론: {len(auto_candidates)}개")
    await queue.put({"type": "progress", "stage": "A", "pct": 80})

    # 7. LLM chain suggestion
    llm_candidates: list[ChainDef] = []
    if req.llm_enabled and llm_engine.enabled:
        await emit("LLM 체인 추론 요청 중...")
        llm_candidates = await llm_suggest_chains(graph.model_dump())
        await emit(f"LLM 체인 제안: {len(llm_candidates)}개")
    await queue.put({"type": "progress", "stage": "A", "pct": 90})

    # 8. Build initial chains.yaml (auto candidates as starting point)
    all_candidates = auto_candidates + [
        c for c in llm_candidates if c.id not in {a.id for a in auto_candidates}
    ]
    chains = ChainsYaml(chains=all_candidates[:3])  # top-3

    # 9. Extract QoS contract
    qos_contract = extract_qos_contract(graph, chains)

    # 10. Save artifacts
    graph_path = stage_dir / "graph.json"
    graph_path.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    await queue.put({"type": "artifact", "name": "graph.json", "size_bytes": graph_path.stat().st_size})

    chains_path = stage_dir / "chains.yaml"
    chains_path.write_text(
        yaml.dump(chains.model_dump(), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    await queue.put({"type": "artifact", "name": "chains.yaml"})

    qos_path = stage_dir / "qos_contract.yaml"
    qos_path.write_text(
        yaml.dump(qos_contract.model_dump(), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    await queue.put({"type": "artifact", "name": "qos_contract.yaml"})

    await emit("Stage A 완료")
    await queue.put({"type": "progress", "stage": "A", "pct": 100})

    return StageAResult(
        graph=graph,
        chains=chains,
        qos_contract=qos_contract,
        chain_candidates=auto_candidates,
        llm_suggestions=llm_candidates,
    )
