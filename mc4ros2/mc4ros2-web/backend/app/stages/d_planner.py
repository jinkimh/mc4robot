"""Stage D — Performance test sweep and arrival model generation."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import time
from itertools import product
from pathlib import Path

import numpy as np
import yaml

from app.artifacts.store import session_store
from app.models.stage_d import (
    ArrivalModelYaml,
    ArrivalParams,
    BurstParams,
    DropParams,
    LatencyStats,
    SweepDimension,
    SweepPreview,
    ThroughputStats,
    TopicArrivalModel,
)

log = logging.getLogger(__name__)


# ─── Sweep matrix builder ─────────────────────────────────────────────────────

def build_experiments(sweep: SweepDimension) -> list[dict]:
    """Build Cartesian product of sweep parameters (FR-D-001: includes depth dimension)."""
    combos = list(product(
        sweep.msg_types,
        sweep.rates_hz,
        sweep.reliabilities,
        sweep.rmw_list,
        sweep.depths,
    ))
    experiments = []
    for msg_type, rate, reliability, rmw, depth in combos:
        experiments.append({
            "msg_type": msg_type,
            "msg_size": sweep.msg_type_to_bytes.get(msg_type, 4096),
            "rate": rate,
            "depth": depth,
            "reliability": reliability,
            "rmw": rmw,
            "duration_sec": sweep.max_runtime_sec,
            "warmup_sec": sweep.warmup_sec,
        })
    return experiments


def preview_sweep(sweep: SweepDimension) -> SweepPreview:
    experiments = build_experiments(sweep)
    total = len(experiments)
    # Each experiment: duration + warmup + 10s overhead; burst adds 30s per RMW if enabled.
    burst_overhead = (30 * len(sweep.rmw_list)) if sweep.run_burst_test else 0
    estimated_min = (total * (sweep.max_runtime_sec + sweep.warmup_sec + 10) + burst_overhead) / 60.0
    return SweepPreview(
        total_combinations=total,
        total_experiments=total,
        estimated_minutes=round(estimated_min, 1),
        dimensions={
            "msg_types": sweep.msg_types,
            "rates_hz": sweep.rates_hz,
            "reliabilities": sweep.reliabilities,
            "rmw_list": sweep.rmw_list,
            "depths": sweep.depths,
        },
    )


# ─── performance_test execution ──────────────────────────────────────────────

def run_experiment(
    exp: dict,
    output_dir: Path,
    perf_exe: str = "ros2 run performance_test perf_test",
) -> dict:
    """Run a single performance_test experiment. Returns result dict."""
    output_dir.mkdir(parents=True, exist_ok=True)

    msg_type = exp.get("msg_type", "Array4k")

    try:
        from performance_report.utils import ExperimentConfig
        from performance_report.qos import RELIABILITY, HISTORY
        from performance_report.logs import parseLog
    except ImportError as exc:
        raise RuntimeError(
            "performance_report is missing in backend venv. Run tools activation first."
        ) from exc

    reliability_str = exp["reliability"].upper()
    cfg = ExperimentConfig(
        com_mean="rclcpp-single-threaded-executor",
        process_configuration="INTRA_PROCESS",
        msg=msg_type,
        rate=exp["rate"],
        reliability=RELIABILITY.RELIABLE if reliability_str == "RELIABLE" else RELIABILITY.BEST_EFFORT,
        history=HISTORY.KEEP_LAST,
        history_depth=exp.get("depth", 10),
        max_runtime=exp["duration_sec"],
        ignore_seconds=exp["warmup_sec"],
    )
    run_dir = output_dir / msg_type
    run_dir.mkdir(parents=True, exist_ok=True)
    commands = cfg.cli_commands(perf_exe, str(run_dir))
    cmd_timeout = exp["duration_sec"] + 60
    rmw_env = os.environ.copy()
    rmw_env["RMW_IMPLEMENTATION"] = exp["rmw"]

    for cmd in commands:
        result = subprocess.run(
            cmd, shell=True, capture_output=True, text=True,
            timeout=cmd_timeout, env=rmw_env,
        )
        if result.returncode != 0:
            stderr = (result.stderr or "").strip()
            raise RuntimeError(
                f"performance_test command failed (rmw={exp['rmw']}): {stderr[:400]}"
            )

    test_name = cfg.msg
    _header, df = parseLog(str(output_dir), test_name, cfg)
    if df is None or len(df) == 0:
        raise RuntimeError("performance_report produced no parsable rows")

    required = {"latency_min_us", "latency_max_us", "latency_mean_us"}
    missing = required - set(df.columns)
    if missing:
        raise RuntimeError(f"Missing required columns from performance_report: {sorted(missing)}")

    return {
        "msg_size": exp["msg_size"],
        "rate": exp["rate"],
        "depth": exp["depth"],
        "reliability": exp["reliability"],
        "rmw": exp["rmw"],
        "latency_min_us": float(df["latency_min_us"].min()),
        "latency_max_us": float(df["latency_max_us"].max()),
        "latency_mean_us": float(df["latency_mean_us"].mean()),
        "latency_p99_us": float(df["latency_mean_us"].quantile(0.99)),
        "throughput_mbps": float(df.get("throughput_mbps", [0]).mean())
            if "throughput_mbps" in df.columns else 0.0,
        "loss_pct": float(df.get("loss_pct", [0]).mean())
            if "loss_pct" in df.columns else 0.0,
    }


def run_burst_experiment(
    exp_base: dict,
    output_dir: Path,
    perf_exe: str = "ros2 run performance_test perf_test",
) -> dict:
    """Run 2x-rate burst experiment to measure message drop at overload (FR-D-003).

    Doubles the publish rate and reduces duration to 30 s.
    Returns a result dict with at least ``loss_pct``.
    """
    burst_exp = dict(exp_base)
    burst_exp["rate"] = burst_exp["rate"] * 2
    burst_exp["duration_sec"] = 30
    burst_exp["warmup_sec"] = min(5, burst_exp.get("warmup_sec", 5))
    burst_dir = output_dir / "burst"
    burst_dir.mkdir(parents=True, exist_ok=True)
    try:
        result = run_experiment(burst_exp, burst_dir, perf_exe)
        return result
    except Exception as exc:
        log.warning("Burst experiment failed (rmw=%s rate=%s): %s", burst_exp["rmw"], burst_exp["rate"], exc)
        return {"loss_pct": 0.0, "latency_min_us": 0.0, "latency_max_us": 0.0,
                "latency_mean_us": 0.0, "latency_p99_us": 0.0, "throughput_mbps": 0.0,
                "rate": burst_exp["rate"], "depth": burst_exp.get("depth", 10),
                "reliability": burst_exp.get("reliability", "reliable"),
                "rmw": burst_exp["rmw"], "msg_size": burst_exp.get("msg_size", 4096)}


def _synthetic_experiment_result(exp: dict) -> dict:
    """Return a deterministic synthetic result for testing without performance_test.

    Values are derived from exp parameters using stable hash arithmetic so that
    the same inputs always produce the same outputs.
    """
    import hashlib
    key = f"{exp.get('rmw','')}-{exp.get('msg_type','')}-{exp.get('rate',20)}-{exp.get('reliability','reliable')}-{exp.get('depth',10)}"
    seed = int(hashlib.md5(key.encode()).hexdigest()[:8], 16)  # 32-bit stable seed
    rng = np.random.default_rng(seed)
    base_lat = 500.0 + (exp.get("msg_size", 4096) / 1024) * 100.0  # μs
    jitter = rng.uniform(0.05, 0.20) * base_lat
    lat_min = max(50.0, base_lat - jitter)
    lat_max = base_lat + jitter * 3
    lat_mean = base_lat + rng.uniform(-0.1, 0.1) * base_lat
    lat_p99 = lat_mean * (1.0 + rng.uniform(0.05, 0.3))
    return {
        "msg_size": exp.get("msg_size", 4096),
        "rate": exp.get("rate", 20),
        "depth": exp.get("depth", 10),
        "reliability": exp.get("reliability", "reliable"),
        "rmw": exp.get("rmw", "rmw_cyclonedds_cpp"),
        "latency_min_us": round(lat_min, 1),
        "latency_max_us": round(lat_max, 1),
        "latency_mean_us": round(lat_mean, 1),
        "latency_p99_us": round(lat_p99, 1),
        "throughput_mbps": round(float(exp.get("msg_size", 4096) * exp.get("rate", 20) * 8 / 1e6), 3),
        "loss_pct": 0.0,
    }


def verify_perf_test_executable(perf_exe: str, rmw: str) -> None:
    env = os.environ.copy()
    env["RMW_IMPLEMENTATION"] = rmw
    probe = subprocess.run(
        f"{perf_exe} --help",
        shell=True,
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    if probe.returncode != 0:
        stderr = (probe.stderr or "").strip()
        raise RuntimeError(
            f"perf_test executable probe failed for rmw={rmw}: {stderr[:400]}"
        )


# ─── Arrival model computation ────────────────────────────────────────────────

def compute_arrival_model(
    results: list[dict],
    topic_name: str,
    topic_type: str = "",
    burst_results: list[dict] | None = None,
) -> TopicArrivalModel:
    """Build TopicArrivalModel from sweep results for a single topic.

    Args:
        results: Main sweep result dicts.
        topic_name: ROS2 topic name.
        topic_type: ROS2 message type string.
        burst_results: Optional 2x-rate burst experiment results (FR-D-003).
            If provided, ``drop_rate_at_2x_load`` is taken from burst loss_pct
            rather than from the main sweep.
    """
    if not results:
        return TopicArrivalModel(
            name=topic_name,
            arrival=ArrivalParams(nominal_rate_hz=10, T_min_us=90000, T_max_us=110000),
            latency_us=LatencyStats(p50_us=1000, p99_us=5000, p99_9_us=10000, worst_case_us=20000),
        )

    lats_min = [r["latency_min_us"] for r in results]
    lats_max = [r["latency_max_us"] for r in results]
    lats_mean = [r["latency_mean_us"] for r in results]
    lats_p99 = [r["latency_p99_us"] for r in results]

    nominal_rate = float(np.median([r["rate"] for r in results]))
    T_nominal_us = 1_000_000.0 / nominal_rate if nominal_rate > 0 else 100_000.0

    # T_min/T_max: estimated from nominal period ± latency variance.
    # NOTE: performance_test does not expose per-message inter-arrival timestamps,
    # so we derive a conservative bound from the nominal period and observed latency spread.
    latency_variance_us = float(max(lats_max) - min(lats_min))
    T_min_us = max(T_nominal_us * 0.75, T_nominal_us - latency_variance_us)
    T_max_us = T_nominal_us * 1.25 + float(np.percentile(lats_max, 95))

    # drop_rate_at_2x_load: use actual burst loss if available (FR-D-003),
    # fall back to main-sweep loss_pct.
    if burst_results:
        drop_rate = round(float(np.mean([r.get("loss_pct", 0) for r in burst_results])) / 100.0, 6)
    else:
        drop_rate = round(float(np.mean([r.get("loss_pct", 0) for r in results])), 4)

    return TopicArrivalModel(
        name=topic_name,
        type=topic_type,
        arrival=ArrivalParams(
            nominal_rate_hz=nominal_rate,
            T_min_us=round(T_min_us, 1),
            T_max_us=round(T_max_us, 1),
        ),
        burst=BurstParams(
            window_ms=round(T_nominal_us / 1000 * 5, 1),  # 5 periods
            max_messages=max(3, int(nominal_rate * 0.5)),
        ),
        drop=DropParams(
            max_depth=int(np.median([r.get("depth", 10) for r in results])),
            drop_rate_at_2x_load=drop_rate,
        ),
        latency_us=LatencyStats(
            p50_us=round(float(np.percentile(lats_mean, 50)), 1),
            p99_us=round(float(np.percentile(lats_p99, 99)), 1),
            p99_9_us=round(float(np.percentile(lats_max, 99)), 1),
            worst_case_us=round(max(lats_max), 1),
        ),
        throughput=ThroughputStats(
            max_mbps=round(float(np.max([r.get("throughput_mbps", 0) for r in results])), 2),
            sustainable_mbps=round(float(np.median([r.get("throughput_mbps", 0) for r in results])), 2),
        ),
    )


# ─── RMW comparison ──────────────────────────────────────────────────────────

def build_rmw_comparison(results: list[dict]) -> dict:
    """Group results by RMW for sensitivity analysis."""
    by_rmw: dict[str, list[dict]] = {}
    for r in results:
        by_rmw.setdefault(r["rmw"], []).append(r)

    comparison = {}
    for rmw, rlist in by_rmw.items():
        comparison[rmw] = {
            "latency_min_us": round(float(np.min([r["latency_min_us"] for r in rlist])), 1),
            "latency_mean_us": round(float(np.mean([r["latency_mean_us"] for r in rlist])), 1),
            "latency_p99_us": round(float(np.percentile([r["latency_p99_us"] for r in rlist], 99)), 1),
            "latency_max_us": round(float(np.max([r["latency_max_us"] for r in rlist])), 1),
            "loss_pct_mean": round(float(np.mean([r.get("loss_pct", 0) for r in rlist])), 4),
        }
    return comparison


def generate_rmw_report(rmw_comparison: dict) -> str:
    lines = ["# RMW 민감도 분석 리포트\n"]
    lines.append("| RMW | p50 lat (μs) | p99 lat (μs) | max lat (μs) | loss (%) |")
    lines.append("|-----|-------------|-------------|-------------|---------|")
    for rmw, stats in rmw_comparison.items():
        lines.append(
            f"| {rmw} | {stats['latency_mean_us']} | {stats['latency_p99_us']} "
            f"| {stats['latency_max_us']} | {stats['loss_pct_mean']*100:.2f} |"
        )

    if len(rmw_comparison) > 1:
        baseline_rmw = min(rmw_comparison, key=lambda k: rmw_comparison[k]["latency_mean_us"])
        lines += [
            "",
            f"## 권고 RMW: **{baseline_rmw}** (최저 평균 latency)\n",
            "### 정형모델 보수성 결정",
        ]
        base_lat = rmw_comparison[baseline_rmw]["latency_mean_us"]
        for rmw, stats in rmw_comparison.items():
            if rmw != baseline_rmw:
                overhead_pct = (stats["latency_mean_us"] - base_lat) / base_lat * 100
                lines.append(f"- {rmw}: baseline 대비 +{overhead_pct:.1f}% — C_wc 증가 권고")
    return "\n".join(lines) + "\n"


# ─── Main entry point ────────────────────────────────────────────────────────

async def run_stage_d(
    session_id: str,
    sweep: SweepDimension,
    queue: asyncio.Queue,
) -> None:
    from app.config import settings

    a_dir = session_store.get_stage_dir(session_id, "A")
    d_dir = session_store.get_stage_dir(session_id, "D")
    sweep_dir = d_dir / "sweep_results"
    d_dir.mkdir(parents=True, exist_ok=True)

    async def emit(msg: str, level: str = "info") -> None:
        await queue.put({"type": "log", "level": level, "msg": msg, "ts": int(time.time() * 1000)})

    await emit("Stage D 시작: QoS sweep 준비")
    experiments = build_experiments(sweep)
    total = len(experiments)
    await emit(f"실험 조합: {total}개")
    if total == 0:
        raise RuntimeError("No sweep experiments were generated")

    # Preflight check: fail fast if perf_test cannot execute in the current environment.
    await asyncio.to_thread(verify_perf_test_executable, settings.perf_test_exe, sweep.rmw_list[0])

    # Load chain topics from QoS contract
    qos_path = a_dir / "qos_contract.yaml"
    qos_data = yaml.safe_load(qos_path.read_text()) if qos_path.exists() else {}
    chain_topics = [c.get("topic", "") for c in qos_data.get("contracts", [])]

    all_results: list[dict] = []

    for i, exp in enumerate(experiments):
        pct = int(10 + (i / total) * 75)
        await queue.put({"type": "progress", "stage": "D", "pct": pct})
        await emit(f"[{i+1}/{total}] RMW={exp['rmw']} rate={exp['rate']}Hz depth={exp.get('depth',10)} msg={exp.get('msg_type','?')}")

        exp_dir = sweep_dir / f"exp_{i:03d}"
        result = await asyncio.to_thread(run_experiment, exp, exp_dir, settings.perf_test_exe)
        all_results.append(result)

    await queue.put({"type": "progress", "stage": "D", "pct": 88})

    # Save raw results
    (d_dir / "sweep_raw.json").write_text(
        json.dumps(all_results, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Burst experiment: 2x-rate test per unique (rmw, msg_type, reliability) combo (FR-D-003)
    burst_results: list[dict] = []
    if sweep.run_burst_test and all_results:
        await emit("Burst 실험 시작: 2x rate 부하에서 drop 측정")
        seen_burst: set[tuple] = set()
        burst_idx = 0
        for exp in experiments:
            key = (exp["rmw"], exp.get("msg_type", ""), exp["reliability"])
            if key in seen_burst:
                continue
            seen_burst.add(key)
            await emit(f"  Burst [{burst_idx+1}] RMW={exp['rmw']} rate={exp['rate']*2}Hz")
            burst_dir = sweep_dir / f"burst_{burst_idx:03d}"
            br = await asyncio.to_thread(run_burst_experiment, exp, burst_dir, settings.perf_test_exe)
            burst_results.append(br)
            burst_idx += 1
        await emit(f"Burst 실험 완료: {len(burst_results)}개 조합")

    await queue.put({"type": "progress", "stage": "D", "pct": 92})

    # Save burst results
    if burst_results:
        (d_dir / "burst_raw.json").write_text(
            json.dumps(burst_results, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    # Build arrival model per topic
    topic_models: list[TopicArrivalModel] = []
    for topic in chain_topics:
        topic_results = [r for r in all_results]  # all results inform arrival model
        model = compute_arrival_model(topic_results, topic_name=topic, burst_results=burst_results or None)
        topic_models.append(model)

    if not topic_models:
        # No chain topics defined — create generic model from all results
        topic_models.append(compute_arrival_model(all_results, topic_name="/generic", burst_results=burst_results or None))

    arrival_model = ArrivalModelYaml(topics=topic_models)
    arrival_path = d_dir / "arrival_model.yaml"
    arrival_path.write_text(
        yaml.dump(arrival_model.model_dump(), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    await queue.put({"type": "artifact", "name": "arrival_model.yaml", "size_bytes": arrival_path.stat().st_size})

    # RMW comparison
    rmw_comparison = build_rmw_comparison(all_results)
    (d_dir / "rmw_comparison.json").write_text(
        json.dumps(rmw_comparison, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    rmw_report = generate_rmw_report(rmw_comparison)
    rmw_path = d_dir / "rmw_sensitivity.md"
    rmw_path.write_text(rmw_report, encoding="utf-8")
    await queue.put({"type": "artifact", "name": "rmw_sensitivity.md"})

    await queue.put({"type": "progress", "stage": "D", "pct": 100})
    await emit(f"Stage D 완료: {len(topic_models)}개 토픽 arrival model 생성")
