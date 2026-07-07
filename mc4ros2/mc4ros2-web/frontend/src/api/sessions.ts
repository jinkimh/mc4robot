import { api } from './client'
import type { SessionMeta } from '../types'

export const Sessions = {
  create: (name?: string, workspacePath?: string) =>
    api.post<SessionMeta>('/session', { name, workspace_path: workspacePath }).then((r) => r.data),

  list: () =>
    api.get<SessionMeta[]>('/session').then((r) => r.data),

  get: (id: string) =>
    api.get<SessionMeta>(`/session/${id}`).then((r) => r.data),

  bindContext: (id: string, contextId: string | null) =>
    api.put<SessionMeta>(`/session/${id}/context`, { context_id: contextId }).then((r) => r.data),

  delete: (id: string) =>
    api.delete(`/session/${id}`),
}
