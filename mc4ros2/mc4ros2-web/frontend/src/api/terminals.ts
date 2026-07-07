import { api } from './client'
import type { TerminalInfo } from '../types'

export const Terminals = {
  create: (payload: {
    context_id: string
    name?: string
    cwd?: string
    cols?: number
    rows?: number
    command?: string
  }) => api.post<TerminalInfo>('/terminals', payload).then((r) => r.data),

  list: () => api.get<TerminalInfo[]>('/terminals').then((r) => r.data),

  get: (terminalId: string) => api.get<TerminalInfo>(`/terminals/${terminalId}`).then((r) => r.data),

  stdin: (terminalId: string, data: string) =>
    api.post(`/terminals/${terminalId}/stdin`, { data }).then((r) => r.data),

  resize: (terminalId: string, cols: number, rows: number) =>
    api.post(`/terminals/${terminalId}/resize`, { cols, rows }).then((r) => r.data),

  close: (terminalId: string) => api.delete(`/terminals/${terminalId}`),
}
