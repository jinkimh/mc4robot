"""Stage C — Trace analysis, WCET bounding, tasks.yaml generation."""

from __future__ import annotations

import asyncio
import csv
import json
import logging
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Optional

import numpy as np
import yaml

from app.artifacts.store import session_store
from app.models.stage_c import (
    BoundingPolicy,
    BlockingBounds,
    DistributionData,
    E2EResult,
    JitterBounds,
    OutlierMethod,
    TaskDef,
    TasksYaml,
    TriggerDef,
    WcetBounds,
)

log = logging.getLogger(__name__)


# ─── Outlier removal ─────────────────────────────────────────────────────────

def remove_outliers(values: np.ndarray, method: OutlierMethod) -> np.ndarray:
    if method == OutlierMethod.IQR:
        q1, q3 = np.percentile(values, [25, 75])
        iqr = q3 - q1
        mask = (values >= q1 - 3 * iqr) & (values <= q3 + 3 * iqr)
        return values[mask]
    elif method == OutlierMethod.SIGMA3:
        mu, sigma = values.mean(), values.std()
        if sigma == 0:
            return values
        mask = np.abs(values - mu) <= 3 * sigma
        return values[mask]
    return values


# ─── Bounding policy application ─────────────────────────────────────────────

def apply_bounding(values_us: np.ndarray, policy: BoundingPolicy) -> WcetBounds:
    cleaned = remove_outliers(values_us, policy.outlier_removal)
    if len(cleaned) == 0:
        cleaned = values_us

    C_wc = float(np.percentile(cleaned, policy.percentile) * (1 + policy.margin_pct / 100))
    C_p50 = float(np.percentile(cleaned, 50))
    C_p99 = float(np.percentile(cleaned, 99))
    n = len(cleaned)

    # Confidence: high ≥ 1000 samples with CV < 0.3
    cv = float(cleaned.std() / cleaned.mean()) if cleaned.mean() > 0 else 1.0
    if n >= policy.min_samples and cv < 0.3:
        confidence = "high"
    elif n >= 300:
        confidence = "medium"
    else:
        confidence = "low"

    return WcetBounds(
        C_wc_us=C_wc,
        C_wc_percentile=policy.percentile,
        C_wc_margin_pct=policy.margin_pct,
        C_p50_us=C_p50,
        C_p99_us=C_p99,
        sample_count=n,
        confidence=confidence,
    )


# ─── Tail analysis ───────────────────────────────────────────────────────────

def analyze_tail(values_us: np.ndarray) -> dict[str, Any]:
    from scipy import stats as scipy_stats
    kurtosis = float(scipy_stats.kurtosis(values_us, fisher=False))
    cv = float(values_us.std() / values_us.mean()) if values_us.mean() > 0 else 0.0
    heavy_tail = kurtosis > 4 or cv > 0.4
    return {
        "kurtosis": round(kurtosis, 3),
        "cv": round(cv, 3),
        "heavy_tail": heavy_tail,
        "sample_count": len(values_us),
    }


# ─── tracetools_analysis integration ─────────────────────────────────────────

def _parse_callback_owner_info(owner_info: Optional[str]) -> tuple[str, str]:
    """Parse owner info string into (callback_type, node_name)."""
    if not owner_info:
        return "unknown", "unknown"

    lines = [line.strip() for line in owner_info.splitlines() if line.strip()]
    if not lines:
        return "unknown", "unknown"

    callback_type = lines[0].lower()
    node_name = "unknown"
    for line in lines[1:]:
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        if key.strip().lower() == "node":
            parsed = value.strip()
            if parsed:
                node_name = parsed
                break
    return callback_type, node_name


def _resolve_process_label(vpid: int, procname: str) -> str:
    """Best-effort process label from /proc cmdline, fallback to procname."""
    cmdline_path = Path(f"/proc/{vpid}/cmdline")
    if not cmdline_path.exists():
        return procname
    try:
        raw = cmdline_path.read_bytes()
    except Exception:
        return procname

    parts = [p.decode("utf-8", errors="ignore").strip() for p in raw.split(b"\x00") if p]
    if not parts:
        return procname

    # Prefer explicit python script arg when present.
    for arg in parts[1:]:
        if arg.endswith(".py"):
            return Path(arg).name

    exe_name = Path(parts[0]).name if parts[0] else procname
    return exe_name or procname


def _load_callback_procname_map(trace_dir: Path) -> dict[int, tuple[str, int]]:
    """Best-effort map: callback pointer -> (procname, vpid) from callback_start."""
    pattern = re.compile(
        r'ros2:callback_start:.*vpid = ([0-9]+), vtid = ([0-9]+), procname = "([^"]+)".*callback = 0x([0-9A-Fa-f]+)'
    )
    result: dict[int, tuple[str, int]] = {}
    cmd = ["babeltrace2", str(trace_dir)]

    try:
        with subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        ) as proc:
            if not proc.stdout:
                return result
            for line in proc.stdout:
                if "ros2:callback_start" not in line:
                    continue
                m = pattern.search(line)
                if not m:
                    continue
                try:
                    vpid = int(m.group(1))
                except ValueError:
                    continue
                procname = m.group(3).strip()
                callback_hex = m.group(4)
                if not procname:
                    continue
                try:
                    callback_ptr = int(callback_hex, 16)
                except ValueError:
                    continue
                result.setdefault(callback_ptr, (procname, vpid))
    except FileNotFoundError:
        return result
    except Exception:
        return result

    return result


def load_trace_callback_profiles(trace_dir: Path) -> list[dict[str, Any]]:
    """Load callback duration profiles with best-effort owner(node) metadata."""
    try:
        from tracetools_analysis.loading import load_file
        from tracetools_analysis.processor import Processor
        from tracetools_analysis.processor.ros2 import Ros2Handler
        from tracetools_analysis.utils.ros2 import Ros2DataModelUtil

        events = load_file(str(trace_dir))
        handler = Ros2Handler()
        processor = Processor(handler)
        try:
            processor.process(events)
        except Processor.RequiredEventNotFoundError:
            # Some traces (or presets) may miss ros2:rcl_init. We can still
            # compute callback durations from callback_start/end pairs.
            processor = Processor(handler)
            processor.process(events, no_required_events_check=True)
        du = Ros2DataModelUtil(handler.data)

        callback_instances = handler.data.callback_instances
        if callback_instances is None or callback_instances.empty:
            return []

        # Build best-effort symbol map. Some callback objects are not registered
        # (e.g., mixed runtimes), so fallback names are required.
        symbol_map: dict[int, str] = {}
        try:
            symbols = du.get_callback_symbols()  # Mapping[int, str]
            symbol_map.update({int(k): str(v) for k, v in symbols.items()})
        except Exception:
            pass

        symbol_rows: dict[int, list[str]] = {}
        callback_symbols_df = handler.data.callback_symbols
        if callback_symbols_df is not None and not callback_symbols_df.empty:
            for obj, row in callback_symbols_df.iterrows():
                obj_int = int(obj)
                raw_symbol = str(row.get("symbol", ""))
                if not raw_symbol:
                    continue
                pretty = du._prettify(raw_symbol)  # type: ignore[attr-defined]
                symbol_rows.setdefault(obj_int, [])
                if pretty not in symbol_rows[obj_int]:
                    symbol_rows[obj_int].append(pretty)
            for obj_int, names in symbol_rows.items():
                if names:
                    symbol_map[obj_int] = " and ".join(names)

        profiles: dict[tuple[str, str, str], dict[str, Any]] = {}
        procname_map: Optional[dict[int, tuple[str, int]]] = None
        callback_objects = callback_instances["callback_object"].dropna().unique().tolist()
        for raw_ptr in callback_objects:
            ptr = int(raw_ptr)
            symbol = symbol_map.get(ptr, f"callback_{ptr:#x}")
            df = du.get_callback_durations(ptr)
            if df is None or df.empty:
                continue

            # duration is np.timedelta64 in nanoseconds -> convert to us
            durations_ns = df["duration"].values.astype("int64")
            durations_us = durations_ns / 1000.0
            durations_us = durations_us[durations_us > 0]
            if len(durations_us) == 0:
                continue

            owner_info: Optional[str]
            try:
                owner_info = du.get_callback_owner_info(ptr)
            except Exception:
                owner_info = None
            callback_type, node_name = _parse_callback_owner_info(owner_info)
            if node_name == "unknown":
                if procname_map is None:
                    procname_map = _load_callback_procname_map(trace_dir)
                proc_info = procname_map.get(ptr) if procname_map else None
                if proc_info:
                    procname, vpid = proc_info
                    node_name = _resolve_process_label(vpid, procname)
                    if callback_type == "unknown":
                        callback_type = "process_fallback"

            # Extract start timestamps for jitter computation (in microseconds)
            timestamps_us: np.ndarray = np.array([], dtype=float)
            try:
                if "timestamp" in df.columns:
                    ts_raw = df["timestamp"].values
                    # timestamps are typically in nanoseconds as int64
                    timestamps_us = ts_raw.astype("int64") / 1000.0
                elif "start_timestamp" in df.columns:
                    ts_raw = df["start_timestamp"].values
                    timestamps_us = ts_raw.astype("int64") / 1000.0
            except Exception:
                pass

            group_key = (symbol, node_name, callback_type)
            if group_key in profiles:
                profiles[group_key]["durations_us"] = np.concatenate(
                    [profiles[group_key]["durations_us"], durations_us]
                )
                if len(timestamps_us) > 0:
                    profiles[group_key]["timestamps_us"] = np.concatenate(
                        [profiles[group_key].get("timestamps_us", np.array([])), timestamps_us]
                    )
            else:
                profiles[group_key] = {
                    "callback_name": symbol,
                    "node_name": node_name,
                    "callback_type": callback_type,
                    "durations_us": durations_us,
                    "timestamps_us": timestamps_us,
                }

        return list(profiles.values())

    except ImportError as exc:
        raise RuntimeError(
            "tracetools_analysis or babeltrace bindings are missing. "
            "Install system babeltrace2/python3-bt2 and retry."
        ) from exc
    except Exception as exc:
        raise RuntimeError(f"Trace load failed for {trace_dir}: {exc}") from exc


def load_trace_callbacks(trace_dir: Path) -> dict[str, np.ndarray]:
    """Load callback durations (μs) from a CTF trace using tracetools_analysis."""
    profiles = load_trace_callback_profiles(trace_dir)
    results: dict[str, np.ndarray] = {}
    for profile in profiles:
        symbol = str(profile.get("callback_name", "unknown"))
        values = np.asarray(profile.get("durations_us", []), dtype=float)
        if len(values) == 0:
            continue
        if symbol in results:
            results[symbol] = np.concatenate([results[symbol], values])
        else:
            results[symbol] = values
    return results


# ─── Statistics summary (for LLM) ───────────────────────────────────────────

def build_stats_summary(
    all_durations: dict[str, np.ndarray],
) -> dict[str, Any]:
    summary = {}
    for name, vals in all_durations.items():
        from scipy import stats as scipy_stats
        summary[name] = {
            "count": len(vals),
            "mean_us": round(float(vals.mean()), 1),
            "std_us": round(float(vals.std()), 1),
            "p50_us": round(float(np.percentile(vals, 50)), 1),
            "p99_us": round(float(np.percentile(vals, 99)), 1),
            "p99_9_us": round(float(np.percentile(vals, 99.9)), 1),
            "max_us": round(float(vals.max()), 1),
            "kurtosis": round(float(scipy_stats.kurtosis(vals, fisher=False)), 2),
            "cv": round(float(vals.std() / vals.mean()) if vals.mean() > 0 else 0, 3),
        }
    return summary


# ─── E2E latency estimation ──────────────────────────────────────────────────

def estimate_e2e(
    chain_tasks: list[TaskDef],
    deadline_ms: float,
) -> E2EResult:
    """Simple additive E2E estimation (pessimistic upper bound)."""
    if not chain_tasks:
        return E2EResult(
            chain_id="unknown",
            deadline_ms=deadline_ms,
            E2E_wc_ms=0.0,
            E2E_p99_ms=0.0,
            E2E_p50_ms=0.0,
            margin_remaining_ms=deadline_ms,
            status="SAFE",
        )
    wc_sum = sum(t.wcet.C_wc_us for t in chain_tasks) / 1000.0
    p99_sum = sum(t.wcet.C_p99_us for t in chain_tasks) / 1000.0
    p50_sum = sum(t.wcet.C_p50_us for t in chain_tasks) / 1000.0
    margin = deadline_ms - wc_sum

    if margin > deadline_ms * 0.2:
        status = "SAFE"
    elif margin > 0:
        status = "MARGINAL"
    else:
        status = "VIOLATED"

    return E2EResult(
        chain_id=chain_tasks[0].chain_ids[0] if chain_tasks[0].chain_ids else "chain_1",
        deadline_ms=deadline_ms,
        E2E_wc_ms=round(wc_sum, 2),
        E2E_p99_ms=round(p99_sum, 2),
        E2E_p50_ms=round(p50_sum, 2),
        margin_remaining_ms=round(margin, 2),
        status=status,
    )


# ─── Markdown report generation ──────────────────────────────────────────────

def generate_bounds_report(
    tasks: list[TaskDef],
    e2e_results: list[E2EResult],
    stats: dict[str, Any],
) -> str:
    lines = [
        "# MC4ROS2 상한 민감도 리포트\n",
        f"생성 시각: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n",
        "## 태스크별 WCET 요약\n",
        "| ID | 이름 | C_wc (μs) | C_p99 (μs) | confidence |",
        "|-----|------|-----------|------------|------------|",
    ]
    for t in tasks:
        lines.append(
            f"| {t.id} | {t.name} | {t.wcet.C_wc_us:.0f} | {t.wcet.C_p99_us:.0f} | {t.confidence} |"
        )

    lines += ["", "## 체인별 E2E latency\n",
              "| 체인 | deadline | E2E_wc | 마진 | 상태 |",
              "|------|---------|--------|------|------|"]
    for e in e2e_results:
        icon = "✅" if e.status == "SAFE" else ("⚠️" if e.status == "MARGINAL" else "❌")
        lines.append(
            f"| {e.chain_id} | {e.deadline_ms}ms | {e.E2E_wc_ms}ms | {e.margin_remaining_ms:.1f}ms | {icon} {e.status} |"
        )

    # Risk callbacks
    risk = [name for name, s in stats.items()
            if s.get("cv", 0) > 0.3 or s.get("kurtosis", 0) > 4]
    if risk:
        lines += ["", "## ⚠️ 위험 콜백 (heavy-tail 또는 고변동)\n"]
        for name in risk:
            s = stats[name]
            lines.append(f"- **{name}**: CV={s['cv']:.2f}, kurtosis={s['kurtosis']:.1f}")

    violated = [e for e in e2e_results if e.status == "VIOLATED"]
    marginal = [e for e in e2e_results if e.status == "MARGINAL"]
    if violated or marginal:
        lines += ["", "## 권고사항\n"]
        for e in violated:
            lines.append(f"- **{e.chain_id}**: deadline VIOLATED — Stage E 모델체킹 필수")
        for e in marginal:
            lines.append(f"- **{e.chain_id}**: 마진 {e.margin_remaining_ms:.1f}ms — 버스트 시나리오 검토 권고")

    return "\n".join(lines) + "\n"


# ─── Inter-arrival jitter from timestamps ────────────────────────────────────

def compute_inter_arrival_jitter(timestamps_us: np.ndarray, percentile: float = 99.9) -> float:
    """Compute worst-case jitter from inter-arrival times of callback invocations.

    J_wc = percentile(|T[i+1] - T[i] - T_nominal|, percentile)
    where T_nominal = median(inter_arrivals).
    """
    if len(timestamps_us) < 3:
        return 0.0
    sorted_ts = np.sort(timestamps_us)
    inter_arrivals = np.diff(sorted_ts)
    inter_arrivals = inter_arrivals[inter_arrivals > 0]
    if len(inter_arrivals) == 0:
        return 0.0
    T_nominal = float(np.median(inter_arrivals))
    deviations = np.abs(inter_arrivals - T_nominal)
    return float(np.percentile(deviations, min(percentile, 100.0)))


# ─── E2E latency from timestamps ─────────────────────────────────────────────

def estimate_e2e_from_timestamps(
    first_timestamps_us: np.ndarray,
    last_timestamps_us: np.ndarray,
    deadline_ms: float,
    chain_id: str,
) -> Optional["E2EResult"]:
    """Estimate E2E latency by pairing first and last callback invocation timestamps.

    Uses sliding window: for each T_first, find the next T_last >= T_first,
    then E2E = T_last - T_first. Returns None if fewer than 10 pairs found.
    """
    if len(first_timestamps_us) < 10 or len(last_timestamps_us) < 10:
        return None

    sorted_first = np.sort(first_timestamps_us)
    sorted_last = np.sort(last_timestamps_us)

    e2e_samples: list[float] = []
    j = 0
    for t_start in sorted_first:
        # Advance pointer to first last_ts >= t_start
        while j < len(sorted_last) and sorted_last[j] < t_start:
            j += 1
        if j >= len(sorted_last):
            break
        t_end = sorted_last[j]
        e2e_us = t_end - t_start
        # Sanity: discard implausibly large values (> 10× deadline)
        if 0 < e2e_us < deadline_ms * 1000 * 10:
            e2e_samples.append(e2e_us)

    if len(e2e_samples) < 10:
        return None

    samples = np.array(e2e_samples)
    wc_ms = float(np.max(samples)) / 1000.0
    p99_ms = float(np.percentile(samples, 99)) / 1000.0
    p50_ms = float(np.percentile(samples, 50)) / 1000.0
    margin = deadline_ms - wc_ms

    if margin > deadline_ms * 0.2:
        status = "SAFE"
    elif margin > 0:
        status = "MARGINAL"
    else:
        status = "VIOLATED"

    return E2EResult(
        chain_id=chain_id,
        deadline_ms=deadline_ms,
        E2E_wc_ms=round(wc_ms, 2),
        E2E_p99_ms=round(p99_ms, 2),
        E2E_p50_ms=round(p50_ms, 2),
        margin_remaining_ms=round(margin, 2),
        status=status,
    )


# ─── Chain-callback mapping ──────────────────────────────────────────────────

def assign_chain_ids(node_name: str, chains: list[dict]) -> list[str]:
    """Match a callback's node_name to chain definitions via short-name comparison."""
    node_short = node_name.split("/")[-1].strip()
    assigned: list[str] = []
    for chain in chains:
        for chain_node in chain.get("nodes", []):
            cn_short = chain_node.split("/")[-1].strip()
            if cn_short and node_short and (
                node_short == cn_short
                or node_short in cn_short
                or cn_short in node_short
            ):
                assigned.append(chain["id"])
                break
    # Fallback: assign to all chains when no match found (better than silently dropping)
    return assigned if assigned else [c["id"] for c in chains]


# ─── Main entry point ────────────────────────────────────────────────────────

async def run_stage_c(
    session_id: str,
    policy: BoundingPolicy,
    queue: asyncio.Queue,
) -> None:
    a_dir = session_store.get_stage_dir(session_id, "A")
    b_dir = session_store.get_stage_dir(session_id, "B")
    c_dir = session_store.get_stage_dir(session_id, "C")
    c_dir.mkdir(parents=True, exist_ok=True)

    async def emit(msg: str, level: str = "info") -> None:
        await queue.put({"type": "log", "level": level, "msg": msg, "ts": int(time.time() * 1000)})

    await emit("Stage C 시작: 트레이스 분석")
    await queue.put({"type": "progress", "stage": "C", "pct": 5})

    # Load chains definition
    chains_data = yaml.safe_load((a_dir / "chains.yaml").read_text())
    chains = chains_data.get("chains", [])

    # Collect trace dirs, applying scenario_policy filter
    all_trace_dirs = [d / "trace" for d in b_dir.iterdir() if d.is_dir() and (d / "trace").exists()]
    if not all_trace_dirs:
        raise FileNotFoundError("No trace directories found in Stage B output")

    if policy.scenario_policy != "worst":
        # Use only the specified scenario
        filtered = [d for d in all_trace_dirs if d.parent.name == policy.scenario_policy]
        if not filtered:
            available = [d.parent.name for d in all_trace_dirs]
            raise FileNotFoundError(
                f"Scenario '{policy.scenario_policy}' not found. "
                f"Available: {available}"
            )
        trace_dirs = filtered
    else:
        trace_dirs = all_trace_dirs

    await emit(f"트레이스 디렉토리 {len(trace_dirs)}개 발견")
    await queue.put({"type": "progress", "stage": "C", "pct": 15})

    # Load and merge durations from all scenarios, preserving node metadata.
    merged_profiles: dict[tuple[str, str, str], dict[str, Any]] = {}
    for trace_dir in trace_dirs:
        await emit(f"트레이스 로드: {trace_dir.parent.name}")
        profiles = await asyncio.to_thread(load_trace_callback_profiles, trace_dir)
        for profile in profiles:
            callback_name = str(profile.get("callback_name", "unknown"))
            node_name = str(profile.get("node_name", "unknown"))
            callback_type = str(profile.get("callback_type", "unknown"))
            values = np.asarray(profile.get("durations_us", []), dtype=float)
            timestamps = np.asarray(profile.get("timestamps_us", []), dtype=float)
            if len(values) == 0:
                continue
            key = (callback_name, node_name, callback_type)
            if key in merged_profiles:
                merged_profiles[key]["durations_us"] = np.concatenate(
                    [merged_profiles[key]["durations_us"], values]
                )
                if len(timestamps) > 0:
                    merged_profiles[key]["timestamps_us"] = np.concatenate(
                        [merged_profiles[key].get("timestamps_us", np.array([])), timestamps]
                    )
            else:
                merged_profiles[key] = {
                    "callback_name": callback_name,
                    "node_name": node_name,
                    "callback_type": callback_type,
                    "durations_us": values,
                    "timestamps_us": timestamps,
                }

    # Build callback_entries list
    callback_entries: list[dict[str, Any]] = []
    for (callback_name, node_name, callback_type), data in merged_profiles.items():
        merged_values = data["durations_us"]
        if len(merged_values) == 0:
            continue
        entry: dict[str, Any] = {
            "callback_name": callback_name,
            "node_name": node_name,
            "callback_type": callback_type,
            "durations_us": merged_values,
            "timestamps_us": data.get("timestamps_us", np.array([])),
        }
        callback_entries.append(entry)

    callback_entries.sort(
        key=lambda item: (
            str(item["callback_name"]),
            str(item["node_name"]),
            str(item["callback_type"]),
        )
    )

    if not callback_entries:
        presets: list[str] = []
        for trace_dir in trace_dirs:
            meta_path = trace_dir.parent / "scenario_meta.json"
            if not meta_path.exists():
                continue
            try:
                scenario_meta = json.loads(meta_path.read_text(encoding="utf-8"))
                preset = scenario_meta.get("tracepoint_preset")
                if isinstance(preset, str):
                    presets.append(preset)
            except Exception:
                continue
        preset_hint = ", ".join(sorted(set(presets))) if presets else "unknown"
        raise RuntimeError(
            "콜백 실행시간 분포를 생성할 데이터가 없습니다. "
            f"현재 Stage B 프리셋: {preset_hint}. "
            "Stage B를 callback_wcet 또는 full로 다시 실행한 뒤 Stage C를 실행하세요."
        )

    all_durations: dict[str, np.ndarray] = {}
    for entry in callback_entries:
        stat_key = (
            f"{entry['callback_name']} @ {entry['node_name']} "
            f"[{entry['callback_type']}]"
        )
        all_durations[stat_key] = np.asarray(entry["durations_us"], dtype=float)

    await queue.put({"type": "progress", "stage": "C", "pct": 40})

    # Build stats summary
    stats = await asyncio.to_thread(build_stats_summary, all_durations)
    (c_dir / "callback_stats.json").write_text(
        json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Build TaskDef per callback
    tasks: list[TaskDef] = []
    distributions: list[dict] = []

    for i, entry in enumerate(callback_entries):
        sym = str(entry["callback_name"])
        node_name = str(entry["node_name"])
        callback_type = str(entry["callback_type"])
        vals = np.asarray(entry["durations_us"], dtype=float)
        timestamps = np.asarray(entry.get("timestamps_us", []), dtype=float)
        wcet = apply_bounding(vals, policy)
        tail = analyze_tail(vals)

        # Inter-arrival jitter: use actual timestamps if available, else proxy
        if len(timestamps) >= 3:
            j_wc = compute_inter_arrival_jitter(timestamps, policy.percentile)
            jitter_source = "inter_arrival_deviation"
        else:
            j_wc = float(np.percentile(vals, policy.percentile) * 0.1)  # 10% of C_wc proxy
            jitter_source = "proxy_0.1_c_wc"

        task = TaskDef(
            id=f"tau_{i+1}",
            name=sym.split("::")[-1] if "::" in sym else sym,
            node=node_name,
            callback_type=callback_type if callback_type else "unknown",
            trigger=TriggerDef(type="periodic", period_ms=50.0),
            wcet=wcet,
            jitter=JitterBounds(J_wc_us=j_wc, source=jitter_source),
            blocking=BlockingBounds(B_wc_us=50.0, source="estimate"),
            chain_ids=assign_chain_ids(node_name, chains),
            confidence=wcet.confidence,
        )
        tasks.append(task)

        # Distribution data for frontend charts
        hist, edges = np.histogram(vals, bins=min(50, len(vals) // 10 + 1))
        distributions.append({
            "callback_id": task.id,
            "callback_name": task.name,
            "node_name": task.node,
            "bins": edges.tolist(),
            "counts": hist.tolist(),
            "C_wc_us": wcet.C_wc_us,
            "C_p99_us": wcet.C_p99_us,
            "C_p50_us": wcet.C_p50_us,
            "sample_count": wcet.sample_count,
            "confidence": wcet.confidence,
        })

    await queue.put({"type": "progress", "stage": "C", "pct": 70})

    # Build a map from chain entry index to its first/last callback timestamps
    # (for timestamp-based E2E estimation)
    chain_ts_map: dict[str, dict[str, np.ndarray]] = {}
    for chain in chains:
        cid = chain["id"]
        chain_node_names = [n.split("/")[-1] for n in chain.get("nodes", [])]
        if not chain_node_names:
            continue
        first_node = chain_node_names[0]
        last_node = chain_node_names[-1]
        first_ts = np.array([], dtype=float)
        last_ts = np.array([], dtype=float)
        for entry in callback_entries:
            node_short = str(entry["node_name"]).split("/")[-1]
            ts = np.asarray(entry.get("timestamps_us", []), dtype=float)
            if len(ts) == 0:
                continue
            if any(node_short == fn or node_short in fn or fn in node_short for fn in [first_node]):
                first_ts = np.concatenate([first_ts, ts])
            if any(node_short == ln or node_short in ln or ln in node_short for ln in [last_node]):
                last_ts = np.concatenate([last_ts, ts])
        chain_ts_map[cid] = {"first_ts": first_ts, "last_ts": last_ts}

    # E2E estimation per chain (timestamps-based first, additive fallback)
    e2e_results: list[E2EResult] = []
    for chain in chains:
        cid = chain["id"]
        deadline_ms = chain.get("deadline_ms", 100.0)
        chain_tasks = [t for t in tasks if cid in t.chain_ids]

        # Try timestamp-based E2E
        ts_data = chain_ts_map.get(cid, {})
        first_ts = ts_data.get("first_ts", np.array([]))
        last_ts = ts_data.get("last_ts", np.array([]))
        e2e = estimate_e2e_from_timestamps(first_ts, last_ts, deadline_ms, cid)

        if e2e is None:
            # Fallback to additive bound
            e2e = estimate_e2e(chain_tasks, deadline_ms)
            e2e.chain_id = cid
        e2e_results.append(e2e)
        if e2e.status in ("MARGINAL", "VIOLATED"):
            await queue.put({
                "type": "warning",
                "code": e2e.status,
                "chain": chain["id"],
                "msg": f"{chain['id']}: E2E={e2e.E2E_wc_ms}ms, margin={e2e.margin_remaining_ms:.1f}ms",
            })

    # Build TasksYaml
    tasks_yaml_obj = TasksYaml(tasks=tasks, chains_e2e=e2e_results)

    # Write artifacts
    tasks_path = c_dir / "tasks.yaml"
    tasks_path.write_text(
        yaml.dump(tasks_yaml_obj.model_dump(), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    await queue.put({"type": "artifact", "name": "tasks.yaml", "size_bytes": tasks_path.stat().st_size})

    # e2e.csv
    e2e_path = c_dir / "e2e.csv"
    with e2e_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "chain_id", "deadline_ms", "E2E_wc_ms", "E2E_p99_ms", "E2E_p50_ms",
            "margin_remaining_ms", "status",
        ])
        writer.writeheader()
        for e in e2e_results:
            writer.writerow(e.model_dump())
    await queue.put({"type": "artifact", "name": "e2e.csv"})

    # bounds_report.md
    report = generate_bounds_report(tasks, e2e_results, stats)
    report_path = c_dir / "bounds_report.md"
    report_path.write_text(report, encoding="utf-8")
    await queue.put({"type": "artifact", "name": "bounds_report.md"})

    # distributions.json (for frontend charts)
    (c_dir / "distributions.json").write_text(
        json.dumps(distributions, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    await queue.put({"type": "progress", "stage": "C", "pct": 100})
    await emit(f"Stage C 완료: {len(tasks)}개 태스크, {len(e2e_results)}개 체인 E2E")
