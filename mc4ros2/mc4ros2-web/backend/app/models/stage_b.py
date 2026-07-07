"""Stage B data models: tracing scenarios and metadata."""

from enum import Enum
from typing import Optional
from pydantic import BaseModel


class TracepointPreset(str, Enum):
    CALLBACK_WCET = "callback_wcet"
    EXECUTOR_QUEUE = "executor_queue"
    DDS_LATENCY = "dds_latency"
    FULL = "full"


TRACEPOINT_SETS: dict[str, list[str]] = {
    TracepointPreset.CALLBACK_WCET: [
        "ros2:rcl_init",
        "ros2:rclcpp_callback_register",
        "ros2:callback_start",
        "ros2:callback_end",
        "ros2:rcl_node_init",
        "ros2:rcl_subscription_init",
        "ros2:rclcpp_subscription_init",
        "ros2:rclcpp_subscription_callback_added",
        "ros2:rcl_timer_init",
        "ros2:rclcpp_timer_callback_added",
        "ros2:rclcpp_timer_link_node",
    ],
    TracepointPreset.EXECUTOR_QUEUE: [
        "ros2:rclcpp_executor_get_next_ready",
        "ros2:rclcpp_executor_wait_for_work",
        "ros2:rclcpp_executor_execute",
    ],
    TracepointPreset.DDS_LATENCY: [
        "ros2:rmw_publish",
        "ros2:rmw_take",
        "ros2:rcl_publish",
        "ros2:rcl_take",
    ],
    TracepointPreset.FULL: [
        "ros2:rcl_init",
        "ros2:rclcpp_callback_register",
        "ros2:callback_start",
        "ros2:callback_end",
        "ros2:rclcpp_executor_get_next_ready",
        "ros2:rclcpp_executor_wait_for_work",
        "ros2:rclcpp_executor_execute",
        "ros2:rmw_publish",
        "ros2:rmw_take",
        "ros2:rcl_publish",
        "ros2:rcl_take",
        "ros2:rcl_node_init",
        "ros2:rcl_subscription_init",
        "ros2:rclcpp_subscription_init",
        "ros2:rclcpp_subscription_callback_added",
        "ros2:rcl_timer_init",
        "ros2:rclcpp_timer_callback_added",
        "ros2:rclcpp_timer_link_node",
    ],
}


class LoadConfig(BaseModel):
    stress_cpu_percent: int = 0          # 0 = no stress
    extra_publishers: list[dict] = []    # [{topic, rate_hz, msg_type (optional)}]
    bag_path: Optional[str] = None       # ros2 bag play <path> --loop


class ScenarioConfig(BaseModel):
    name: str                            # "normal" | "max_load" | "burst"
    duration_sec: int = 30
    warmup_sec: int = 5
    load: LoadConfig = LoadConfig()
    tracepoint_preset: TracepointPreset = TracepointPreset.CALLBACK_WCET
    custom_tracepoints: list[str] = []   # overrides preset if non-empty


class RunStageBRequest(BaseModel):
    context_id: str
    auto_preflight: bool = True
    allow_cached_preflight: bool = True
    preflight_ttl_sec: int = 60
    scenarios: list[ScenarioConfig] = [
        ScenarioConfig(name="normal"),
        ScenarioConfig(name="max_load", load=LoadConfig(stress_cpu_percent=80)),
    ]


class ScenarioMeta(BaseModel):
    scenario: str
    collected_at: str
    duration_sec: int
    warmup_sec: int
    tracepoint_preset: str = "unknown"
    system: dict = {}
    load_config: dict = {}
    tracepoints: list[str] = []
    trace_path: str = ""
    node_snapshot_at: Optional[str] = None
    observed_nodes: list[str] = []
    observed_node_count: int = 0
    runtime_graph_snapshot_at: Optional[str] = None
    runtime_graph_path: Optional[str] = None
    runtime_graph_source: Optional[str] = None
    runtime_graph_node_count: Optional[int] = None
    runtime_graph_topic_count: Optional[int] = None
    runtime_graph_warnings: list[str] = []
    chains_covered: list[str] = []
    event_count: Optional[int] = None
    size_bytes: Optional[int] = None
