"""Stage A data models: workspace scan, graph, chains, QoS contract."""

from typing import Any, Optional
from pydantic import BaseModel


class ScanRequest(BaseModel):
    workspace_path: str
    launch_path: Optional[str] = None
    use_runtime: bool = True
    include_cpp_scan: bool = False
    ros_domain_id: int = 0
    llm_enabled: bool = True


class QosSettings(BaseModel):
    reliability: str = "RELIABLE"
    durability: str = "VOLATILE"
    depth: int = 10
    deadline_ms: Optional[float] = None
    lifespan_ms: Optional[float] = None
    keep_last: bool = True


class TopicInfo(BaseModel):
    name: str
    type: str
    publishers: list[str] = []
    subscribers: list[str] = []
    qos: QosSettings = QosSettings()


class NodeInfo(BaseModel):
    id: str
    package: str = ""
    executable: str = ""
    namespace: str = "/"
    publishers: list[str] = []
    subscribers: list[str] = []
    services: list[str] = []
    callback_groups: list[str] = []
    executor: str = "single_threaded"


class GraphJson(BaseModel):
    nodes: list[NodeInfo] = []
    topics: list[TopicInfo] = []
    services: list[dict[str, Any]] = []
    meta: dict[str, Any] = {}


class TriggerDef(BaseModel):
    type: str = "periodic"       # "periodic" | "event_driven"
    period_ms: Optional[float] = None


class ChainDef(BaseModel):
    id: str
    name: str
    priority: str = "critical"
    deadline_ms: float = 100.0
    nodes: list[str] = []
    topics: list[str] = []
    trigger: TriggerDef = TriggerDef()
    rationale: str = ""
    source: str = "auto"         # "auto" | "llm" | "user"


class ChainsYaml(BaseModel):
    chains: list[ChainDef] = []


class QosContractEntry(BaseModel):
    topic: str
    reliability: str = "RELIABLE"
    durability: str = "VOLATILE"
    depth: int = 10
    deadline_ms: Optional[float] = None
    lifespan_ms: Optional[float] = None
    keep_last: bool = True


class QosContract(BaseModel):
    version: str = "1.0"
    contracts: list[QosContractEntry] = []
    analysis_scope: dict[str, Any] = {}


class StageAResult(BaseModel):
    graph: GraphJson
    chains: ChainsYaml
    qos_contract: QosContract
    chain_candidates: list[ChainDef] = []   # pre-confirmation candidates
    llm_suggestions: list[ChainDef] = []    # LLM-generated candidates
