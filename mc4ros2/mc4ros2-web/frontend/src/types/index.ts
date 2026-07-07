// ─── Session ─────────────────────────────────────────────────────────────────

export type StageStatus = 'pending' | 'running' | 'complete' | 'failed' | 'cancelled' | 'skipped'

export interface StageInfo {
  status: StageStatus
  started_at?: string
  finished_at?: string
  error?: string
  duration_sec?: number
}

export interface SessionMeta {
  session_id: string
  name?: string
  workspace_path?: string
  context_id?: string | null
  created_at: string
  updated_at: string
  stages: Record<string, StageInfo>
  readiness_pct: number
}

// ─── Execution Context ───────────────────────────────────────────────────────

export type ContextStatus = 'idle' | 'validating' | 'ready' | 'invalid'
export type PreflightCheckStatus = 'ok' | 'warn' | 'fail'
export type PreflightStatus = 'ready' | 'invalid'

export interface PreflightRequest {
  check_ros2_cli?: boolean
  check_tracing?: boolean
  check_lttng?: boolean
  check_graph?: boolean
}

export interface PreflightResult {
  status: PreflightStatus
  checks: Record<string, PreflightCheckStatus>
  messages: string[]
  checked_at: string
}

export interface ExecutionContextCreate {
  name: string
  ros_setup: string
  overlay_setup: string
  extra_setups?: string[]
  ros_domain_id?: number
  rmw_implementation?: string | null
  cwd?: string | null
}

export interface ExecutionContext {
  context_id: string
  name: string
  ros_setup: string
  overlay_setup: string
  extra_setups: string[]
  ros_domain_id: number
  rmw_implementation?: string | null
  cwd?: string | null
  status: ContextStatus
  last_preflight?: PreflightResult | null
  created_at: string
  updated_at: string
}

// ─── Embedded Terminal / Run ────────────────────────────────────────────────

export type TerminalStatus = 'open' | 'closing' | 'closed'

export interface TerminalInfo {
  terminal_id: string
  context_id: string
  name: string
  cwd: string
  status: TerminalStatus
  pid?: number | null
  exit_code?: number | null
  created_at: string
  updated_at: string
}

export interface RunProfileCommand {
  command_id: string
  cmd: string
  terminal_name: string
  restart_policy: string
  depends_on: string[]
}

export interface RunProfileHealthCheck {
  cmd: string
}

export interface RunProfile {
  profile_id: string
  name: string
  commands: RunProfileCommand[]
  health_checks: RunProfileHealthCheck[]
}

export type RunState = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
export type RunErrorType = 'environment' | 'command' | 'permission' | 'health'

export interface RunInfo {
  run_id: string
  context_id: string
  session_id?: string | null
  profile_id: string
  status: RunState
  created_at: string
  updated_at: string
  started_at?: string
  finished_at?: string
  terminal_ids: string[]
  error_type?: RunErrorType | null
  failed_stage?: string | null
  failed_command?: string | null
  stderr_preview: string[]
  message?: string | null
}

// ─── Workspace Browser ────────────────────────────────────────────────────────

export interface WorkspaceNode {
  name: string
  rel_path: string
  kind: 'dir' | 'file'
  children?: WorkspaceNode[]
  truncated?: boolean
}

export interface WorkspaceTreeResponse {
  root_name: string
  root_path: string
  node_count: number
  tree: WorkspaceNode
}

export interface WorkspaceFilePreview {
  rel_path: string
  size_bytes: number
  is_binary: boolean
  truncated: boolean
  content: string | null
}

// ─── Stage A ─────────────────────────────────────────────────────────────────

export interface QosSettings {
  reliability: string
  durability: string
  depth: number
  deadline_ms?: number
  lifespan_ms?: number
}

export interface TopicInfo {
  name: string
  type: string
  publishers: string[]
  subscribers: string[]
  qos: QosSettings
}

export interface NodeInfo {
  id: string
  package: string
  executable: string
  namespace: string
  publishers: string[]
  subscribers: string[]
  services: string[]
  callback_groups: string[]
  executor: string
}

export interface GraphJson {
  nodes: NodeInfo[]
  topics: TopicInfo[]
  services: unknown[]
  meta: Record<string, unknown>
}

export interface ChainDef {
  id: string
  name: string
  priority: string
  deadline_ms: number
  nodes: string[]
  topics: string[]
  trigger: { type: string; period_ms?: number }
  rationale: string
  source: 'auto' | 'llm' | 'user'
}

export interface ChainsYaml {
  chains: ChainDef[]
}

// ─── Stage B ─────────────────────────────────────────────────────────────────

export type TracepointPreset = 'callback_wcet' | 'executor_queue' | 'dds_latency' | 'full'

export interface ScenarioConfig {
  name: string
  duration_sec: number
  warmup_sec: number
  load: { stress_cpu_percent: number; extra_publishers: unknown[] }
  tracepoint_preset: TracepointPreset
}

export interface StageBCallbackStat {
  callback_name: string
  node_name?: string
  callback_type?: string
  sample_count: number
  mean_us: number
  p95_us: number
  p99_us: number
  max_us: number
}

export interface StageBExecutorMetrics {
  available: boolean
  error?: string
  event_count?: number
  get_next_ready_count?: number
  execute_count?: number
  wait_for_work_count?: number
  ready_without_execute_count?: number
  execute_per_ready_pct?: number
  wait_timeout_negative_pct?: number
  top_procname?: string | null
  top_procname_events?: number
  ready_by_proc?: Record<string, number>
  execute_by_proc?: Record<string, number>
  wait_by_proc?: Record<string, number>
  event_by_proc?: Record<string, number>
}

export interface StageBDdsMetrics {
  available: boolean
  error?: string
  event_count?: number
  rmw_publish_count?: number
  rmw_take_count?: number
  rmw_take_success_count?: number
  rmw_take_success_pct?: number
  rcl_publish_count?: number
  rcl_take_count?: number
  publish_interval_p50_ms?: number | null
  publish_interval_p95_ms?: number | null
  take_success_interval_p50_ms?: number | null
  take_success_interval_p95_ms?: number | null
  top_publisher_procname?: string | null
  top_publisher_count?: number
  top_taker_procname?: string | null
  top_taker_count?: number
  publish_by_proc?: Record<string, number>
  take_by_proc?: Record<string, number>
  take_success_by_proc?: Record<string, number>
}

export interface StageBScenarioStats {
  scenario: string
  callback_count: number
  sample_count: number
  data_source?: 'trace' | 'synthetic'
  tracepoint_preset?: string
  tracepoint_count?: number
  callbacks: StageBCallbackStat[]
  executor_metrics?: StageBExecutorMetrics | null
  dds_metrics?: StageBDdsMetrics | null
}

export interface StageBExecutionGraphNode {
  id: string
  label: string
  package?: string
  executable?: string
  namespace?: string
  chain_ids: string[]
  chain_status: string
  callback?: {
    callback_count: number
    sample_count: number
    p99_us_max: number
    max_us_max: number
    mean_us_weighted: number
  } | null
  executor?: {
    ready_count: number
    execute_count: number
    wait_count: number
    execute_per_ready_pct: number
  } | null
  dds?: {
    publish_count: number
    take_count: number
    take_success_count: number
    take_success_pct: number
  } | null
}

export interface StageBExecutionGraphTopic {
  id: string
  name: string
  type?: string
  publishers: string[]
  subscribers: string[]
  publisher_chain_status: string
  subscriber_chain_status: string
}

export interface StageBExecutionGraphChain {
  chain_id: string
  name: string
  deadline_ms?: number
  status: string
  e2e_wc_ms?: number | null
  margin_remaining_ms?: number | null
  node_ids: string[]
  raw_nodes: string[]
}

export interface StageBExecutionGraphPayload {
  session_id: string
  generated_at: string
  selected_scenario?: string | null
  available_scenarios: string[]
  graph_source?: string
  graph_snapshot_at?: string | null
  nodes: StageBExecutionGraphNode[]
  topics: StageBExecutionGraphTopic[]
  chains: StageBExecutionGraphChain[]
  scenario_metrics?: {
    scenario?: string
    tracepoint_preset?: string
    callback_count?: number
    sample_count?: number
    executor_metrics?: StageBExecutorMetrics | null
    dds_metrics?: StageBDdsMetrics | null
  } | null
  diagnostics?: string[]
  unresolved_callback_nodes?: string[]
}

// ─── Stage C ─────────────────────────────────────────────────────────────────

export interface BoundingPolicy {
  percentile: number
  margin_pct: number
  outlier_removal: 'IQR' | '3sigma' | 'none'
  min_samples: number
}

export interface E2EResult {
  chain_id: string
  deadline_ms: number
  E2E_wc_ms: number
  E2E_p99_ms: number
  E2E_p50_ms: number
  margin_remaining_ms: number
  status: 'SAFE' | 'MARGINAL' | 'VIOLATED'
}

export interface DistributionData {
  callback_id: string
  callback_name: string
  node_name?: string
  bins: number[]
  counts: number[]
  C_wc_us: number
  C_p99_us: number
  C_p50_us: number
  sample_count: number
  confidence: string
}

// ─── WebSocket events ─────────────────────────────────────────────────────────

export type WsEventType =
  | 'log'
  | 'progress'
  | 'artifact'
  | 'warning'
  | 'stage_complete'
  | 'stage_failed'

export interface WsLogEvent {
  type: 'log'
  level: 'info' | 'warn' | 'error'
  msg: string
  ts: number
}

export interface WsProgressEvent {
  type: 'progress'
  stage: string
  pct: number
  sub_task?: string
}

export interface WsArtifactEvent {
  type: 'artifact'
  name: string
  size_bytes?: number
}

export interface WsWarningEvent {
  type: 'warning'
  code: string
  chain?: string
  msg: string
}

export interface WsStageCompleteEvent {
  type: 'stage_complete'
  stage: string
  duration_sec: number
}

export interface WsStageFailedEvent {
  type: 'stage_failed'
  stage: string
  error: string
}

export type WsEvent =
  | WsLogEvent
  | WsProgressEvent
  | WsArtifactEvent
  | WsWarningEvent
  | WsStageCompleteEvent
  | WsStageFailedEvent

// ─── Checklist ───────────────────────────────────────────────────────────────

export interface CheckItem {
  item: string
  status: 'PASS' | 'WARN' | 'FAIL'
  detail: string
}

// ─── Stage E Readiness ───────────────────────────────────────────────────────

export type ReadinessStatus = 'PASS' | 'PASS_WITH_WARNINGS' | 'FAIL'
export type ReadinessSeverity = 'PASS' | 'WARN' | 'FAIL' | 'INFO'

export interface ReadinessCheck {
  check_id: string
  severity: ReadinessSeverity
  status: ReadinessSeverity
  affected_artifact: string
  affected_entity: string
  message: string
  reason_code: string
  recommended_action: string
  acknowledged: boolean
  uncertainty_flags: string[]
  timestamp: string
  details: Record<string, unknown>
}

export interface ReadinessResult {
  version: string
  overall_status: ReadinessStatus
  generated_at: string
  checks: ReadinessCheck[]
}
