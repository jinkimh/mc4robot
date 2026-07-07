"""Stage C data models: bounding policy, tasks, E2E results."""

from enum import Enum
from typing import Optional
from pydantic import BaseModel


class OutlierMethod(str, Enum):
    IQR = "IQR"
    SIGMA3 = "3sigma"
    NONE = "none"


class BoundingPolicy(BaseModel):
    percentile: float = 99.9
    margin_pct: float = 20.0
    outlier_removal: OutlierMethod = OutlierMethod.IQR
    min_samples: int = 1000
    scenario_policy: str = "worst"   # "worst" | specific scenario name


class WcetBounds(BaseModel):
    C_wc_us: float
    C_wc_percentile: float
    C_wc_margin_pct: float
    C_p50_us: float
    C_p99_us: float
    sample_count: int
    confidence: str   # "high" | "medium" | "low"


class JitterBounds(BaseModel):
    J_wc_us: float
    source: str = "inter_arrival_deviation"


class BlockingBounds(BaseModel):
    B_wc_us: float
    source: str = "estimate"   # "estimate" | "lock_contention"


class TriggerDef(BaseModel):
    type: str = "periodic"
    period_ms: Optional[float] = None


class TaskDef(BaseModel):
    id: str
    name: str
    node: str
    callback_type: str = "subscription"   # "subscription" | "timer" | "service"
    topic: Optional[str] = None
    trigger: TriggerDef = TriggerDef()
    wcet: WcetBounds
    jitter: JitterBounds
    blocking: BlockingBounds
    callback_group: str = "MutuallyExclusive"
    executor: str = "single_threaded"
    chain_ids: list[str] = []
    scenario_source: str = "max_load"
    confidence: str = "medium"
    user_override: bool = False


class E2EResult(BaseModel):
    chain_id: str
    deadline_ms: float
    E2E_wc_ms: float
    E2E_p99_ms: float
    E2E_p50_ms: float
    margin_remaining_ms: float
    status: str   # "SAFE" | "MARGINAL" | "VIOLATED"


class TasksYaml(BaseModel):
    version: str = "1.0"
    executor: str = "single_threaded"
    tasks: list[TaskDef] = []
    chains_e2e: list[E2EResult] = []


class RunStageCRequest(BaseModel):
    context_id: str
    bounding_policy: BoundingPolicy = BoundingPolicy()


class DistributionData(BaseModel):
    """Histogram data for frontend chart rendering."""
    callback_id: str
    callback_name: str
    node_name: str = "unknown"
    bins: list[float]      # bin edges (μs)
    counts: list[int]
    C_wc_us: float
    C_p99_us: float
    C_p50_us: float
    sample_count: int
    confidence: str
