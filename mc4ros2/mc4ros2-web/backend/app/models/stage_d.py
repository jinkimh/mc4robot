"""Stage D data models: performance test sweep and arrival model."""

from typing import Optional
from pydantic import BaseModel, Field


class SweepDimension(BaseModel):
    rmw_list: list[str] = ["rmw_cyclonedds_cpp"]
    msg_types: list[str] = Field(default=["Array4k"], description="Message type names (Array1k, Array4k, ...)")
    rates_hz: list[int] = [20]
    reliabilities: list[str] = ["reliable"]
    depths: list[int] = Field(default=[10], description="QoS history depth values to sweep (FR-D-001)")
    max_runtime_sec: int = 60
    warmup_sec: int = 5
    run_burst_test: bool = Field(default=True, description="Run 2x-rate burst experiment after main sweep (FR-D-003)")
    # Derived: map msg_type to bytes
    @property
    def msg_type_to_bytes(self) -> dict[str, int]:
        mapping = {
            "Array1k": 1024, "Array4k": 4096, "Array16k": 16384,
            "Array60k": 61440, "Array256k": 262144,
        }
        return {m: mapping.get(m, 4096) for m in self.msg_types}


class RunStageDRequest(BaseModel):
    context_id: str
    sweep: SweepDimension = Field(default_factory=SweepDimension)


class SweepPreviewRequest(BaseModel):
    sweep: SweepDimension = Field(default_factory=SweepDimension)


class ArrivalParams(BaseModel):
    nominal_rate_hz: float
    T_min_us: float
    T_max_us: float


class BurstParams(BaseModel):
    window_ms: float = 100.0
    max_messages: int = 3
    model: str = "leaky_bucket"


class DropParams(BaseModel):
    condition: str = "queue_full"
    max_depth: int = 10
    drop_rate_at_2x_load: float = 0.0


class LatencyStats(BaseModel):
    p50_us: float
    p99_us: float
    p99_9_us: float
    worst_case_us: float


class ThroughputStats(BaseModel):
    max_mbps: float
    sustainable_mbps: float


class TopicArrivalModel(BaseModel):
    name: str
    type: str = ""
    publisher_node: str = ""
    rmw: str = "rmw_cyclonedds_cpp"
    qos: dict = {}
    arrival: ArrivalParams
    burst: BurstParams = BurstParams()
    drop: DropParams = DropParams()
    latency_us: LatencyStats
    throughput: Optional[ThroughputStats] = None


class ArrivalModelYaml(BaseModel):
    version: str = "1.0"
    topics: list[TopicArrivalModel] = []


class SweepPreview(BaseModel):
    total_combinations: int
    total_experiments: int  # alias
    estimated_minutes: float
    dimensions: dict
