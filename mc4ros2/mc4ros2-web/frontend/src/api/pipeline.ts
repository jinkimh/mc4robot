import { api } from './client'
import type { BoundingPolicy, CheckItem, DistributionData, ReadinessResult } from '../types'

const base = (id: string) => `/session/${id}`

// ─── Stage A ─────────────────────────────────────────────────────────────────
export const StageA = {
  scan: (
    id: string,
    payload: {
      workspace_path: string
      llm_enabled?: boolean
      use_runtime?: boolean
      include_cpp_scan?: boolean
      ros_domain_id?: number
    },
  ) =>
    api.post(`${base(id)}/stage-a/scan`, payload).then((r) => r.data),

  cancel: (id: string) =>
    api.delete(`${base(id)}/stage-a/run`).then((r) => r.data),

  uploadWorkspace: (
    id: string,
    files: FileList,
    onProgress?: (pct: number) => void,
  ) => {
    const formData = new FormData()
    const paths: string[] = []
    for (const file of Array.from(files)) {
      formData.append('files', file)
      paths.push((file as File & { webkitRelativePath: string }).webkitRelativePath || file.name)
    }
    formData.append('paths', JSON.stringify(paths))
    return api
      .post<{ workspace_path: string }>(`${base(id)}/upload-workspace`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
        onUploadProgress: (e) => {
          if (onProgress && e.total) onProgress(Math.round((e.loaded / e.total) * 100))
        },
      })
      .then((r) => r.data)
  },

  llmChains: (id: string) =>
    api.post(`${base(id)}/stage-a/llm-chains`).then((r) => r.data),

  launchRqtGraph: (id: string, rosDomainId = 0) =>
    api.post(`${base(id)}/stage-a/rqt-graph/launch`, null, { params: { ros_domain_id: rosDomainId } }).then((r) => r.data),

  rqtGraphStatus: (id: string) =>
    api.get<{ running: boolean; pid: number | null }>(`${base(id)}/stage-a/rqt-graph/status`).then((r) => r.data),

  stopRqtGraph: (id: string) =>
    api.delete(`${base(id)}/stage-a/rqt-graph`).then((r) => r.data),

  workspaceTree: (id: string, maxDepth = 6, maxChildren = 200) =>
    api.get(`${base(id)}/workspace/tree`, { params: { max_depth: maxDepth, max_children: maxChildren } }).then((r) => r.data),

  workspaceFile: (id: string, relPath: string) =>
    api.get(`${base(id)}/workspace/file`, { params: { rel_path: relPath } }).then((r) => r.data),

  status: (id: string) =>
    api.get<{ status: string; error?: string }>(`${base(id)}/stage-a/status`).then((r) => r.data),
}

// ─── Stage B ─────────────────────────────────────────────────────────────────
export const StageB = {
  run: (
    id: string,
    scenarios: unknown[],
    contextId: string,
    autoPreflight = true,
    allowCachedPreflight = true,
    preflightTtlSec = 60,
  ) =>
    api.post(`${base(id)}/stage-b/run`, {
      scenarios,
      auto_preflight: autoPreflight,
      allow_cached_preflight: allowCachedPreflight,
      preflight_ttl_sec: preflightTtlSec,
      context_id: contextId,
    }).then((r) => r.data),

  cancel: (id: string) =>
    api.delete(`${base(id)}/stage-b/run`).then((r) => r.data),

  traces: (id: string) =>
    api.get(`${base(id)}/stage-b/traces`).then((r) => r.data),

  callbackStats: (id: string) =>
    api.get(`${base(id)}/stage-b/callback-stats`).then((r) => r.data),

  executionGraph: (id: string, scenario?: string) =>
    api.get(`${base(id)}/stage-b/execution-graph`, {
      params: scenario ? { scenario } : undefined,
    }).then((r) => r.data),

  callbackStatsExportUrl: (
    id: string,
    options?: {
      format?: 'csv' | 'json'
      scenario?: string
      view?: 'callback_wcet' | 'executor_queue' | 'dds_latency' | 'full'
    },
  ) => {
    const params = new URLSearchParams()
    if (options?.format) params.set('format', options.format)
    if (options?.scenario) params.set('scenario', options.scenario)
    if (options?.view) params.set('view', options.view)
    const query = params.toString()
    return `/api${base(id)}/stage-b/callback-stats/export${query ? `?${query}` : ''}`
  },

  preflightHistory: (id: string) =>
    api.get(`${base(id)}/stage-b/preflight-history`).then((r) => r.data),

  runtimeLive: (id: string, contextId?: string) =>
    api.get(`${base(id)}/stage-b/runtime-live`, {
      params: contextId ? { context_id: contextId } : undefined,
    }).then((r) => r.data),

  status: (id: string) =>
    api.get<{ status: string; error?: string }>(`${base(id)}/stage-b/status`).then((r) => r.data),
}

// ─── Stage C ─────────────────────────────────────────────────────────────────
export const StageC = {
  run: (id: string, policy: BoundingPolicy, contextId: string) =>
    api.post(`${base(id)}/stage-c/run`, { context_id: contextId, bounding_policy: policy }).then((r) => r.data),

  cancel: (id: string) =>
    api.delete(`${base(id)}/stage-c/run`).then((r) => r.data),

  distributions: (id: string) =>
    api.get<DistributionData[]>(`${base(id)}/stage-c/distributions`).then((r) => r.data),

  llmPolicy: (id: string) =>
    api.post(`${base(id)}/stage-c/llm-policy`).then((r) => r.data),

  status: (id: string) =>
    api.get<{ status: string; error?: string }>(`${base(id)}/stage-c/status`).then((r) => r.data),
}

// ─── Stage D ─────────────────────────────────────────────────────────────────
export const StageD = {
  sweepPreview: (id: string, sweep: unknown) =>
    api.post(`${base(id)}/stage-d/sweep-preview`, { sweep }).then((r) => r.data),

  run: (id: string, sweep: unknown, contextId: string) =>
    api.post(`${base(id)}/stage-d/run`, { context_id: contextId, sweep }).then((r) => r.data),

  cancel: (id: string) =>
    api.delete(`${base(id)}/stage-d/run`).then((r) => r.data),

  llmRmw: (id: string) =>
    api.post(`${base(id)}/stage-d/llm-rmw`).then((r) => r.data),

  status: (id: string) =>
    api.get<{ status: string; error?: string }>(`${base(id)}/stage-d/status`).then((r) => r.data),
}

// ─── Artifacts ───────────────────────────────────────────────────────────────
export const Artifacts = {
  // Returns parsed JSON (backend returns application/json for .json, text for .yaml)
  get: (id: string, name: string) =>
    api.get(`${base(id)}/artifacts/${name}`).then((r) => r.data),

  put: (id: string, name: string, data: unknown) =>
    api.put(`${base(id)}/artifacts/${name}`, data).then((r) => r.data),
}

// ─── Export ──────────────────────────────────────────────────────────────────
export const Export = {
  checklist: (id: string) =>
    api.get<CheckItem[]>(`${base(id)}/export/checklist`).then((r) => r.data),

  readiness: (id: string) =>
    api.get<ReadinessResult>(`${base(id)}/export/readiness`).then((r) => r.data),

  acknowledge: (id: string, checkIds: string[]) =>
    api.post<ReadinessResult>(`${base(id)}/export/acknowledge`, { check_ids: checkIds }).then((r) => r.data),

  loadDemoSeed: (id: string) =>
    api.post(`${base(id)}/export/demo-seed`).then((r) => r.data),

  generate: (id: string, checkIds: string[] = []) =>
    api.post(`${base(id)}/export`, { check_ids: checkIds }).then((r) => r.data),

  downloadUrl: (id: string) => `/api${base(id)}/export/download`,
}
