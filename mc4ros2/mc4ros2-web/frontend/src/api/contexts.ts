import { api } from './client'
import type {
  ExecutionContext,
  ExecutionContextCreate,
  PreflightRequest,
  PreflightResult,
} from '../types'

const base = '/contexts'

export const Contexts = {
  list: () =>
    api.get<ExecutionContext[]>(base).then((r) => r.data),

  get: (contextId: string) =>
    api.get<ExecutionContext>(`${base}/${contextId}`).then((r) => r.data),

  create: (payload: ExecutionContextCreate) =>
    api.post<ExecutionContext>(base, payload).then((r) => r.data),

  delete: (contextId: string) =>
    api.delete(`${base}/${contextId}`),

  preflight: (contextId: string, payload: PreflightRequest = {}) =>
    api.post<PreflightResult>(`${base}/${contextId}/preflight`, payload).then((r) => r.data),
}
