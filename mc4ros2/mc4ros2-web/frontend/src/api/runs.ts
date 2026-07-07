import { api } from './client'
import type { RunInfo, RunProfile } from '../types'

export const Runs = {
  profiles: () => api.get<RunProfile[]>('/runs/profiles').then((r) => r.data),
  list: (contextId?: string) =>
    api
      .get<RunInfo[]>('/runs', { params: contextId ? { context_id: contextId } : undefined })
      .then((r) => r.data),

  create: (payload: { context_id: string; session_id?: string; profile_id: string; args?: Record<string, unknown> }) =>
    api.post<RunInfo>('/runs', payload).then((r) => r.data),

  get: (runId: string) => api.get<RunInfo>(`/runs/${runId}`).then((r) => r.data),

  cancel: (runId: string) => api.delete(`/runs/${runId}`),
}
