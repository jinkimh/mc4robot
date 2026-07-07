import { create } from 'zustand'
import type { SessionMeta } from '../types'
import { Sessions } from '../api/sessions'

interface SessionStore {
  sessions: SessionMeta[]
  activeSession: SessionMeta | null
  loading: boolean
  error: string | null

  fetchSessions: () => Promise<void>
  createSession: (name?: string, workspacePath?: string) => Promise<SessionMeta>
  setActiveSession: (session: SessionMeta) => void
  refreshActive: () => Promise<void>
  deleteSession: (id: string) => Promise<void>
}

export const useSessionStore = create<SessionStore>((set, get) => ({
  sessions: [],
  activeSession: null,
  loading: false,
  error: null,

  fetchSessions: async () => {
    set({ loading: true, error: null })
    try {
      const sessions = await Sessions.list()
      set({ sessions, loading: false })
    } catch (e) {
      set({ error: String(e), loading: false })
    }
  },

  createSession: async (name, workspacePath) => {
    const session = await Sessions.create(name, workspacePath)
    set((state) => ({ sessions: [session, ...state.sessions], activeSession: session }))
    return session
  },

  setActiveSession: (session) => set({ activeSession: session }),

  refreshActive: async () => {
    const active = get().activeSession
    if (!active) return
    const updated = await Sessions.get(active.session_id)
    set((state) => ({
      activeSession: updated,
      sessions: state.sessions.map((s) =>
        s.session_id === updated.session_id ? updated : s
      ),
    }))
  },

  deleteSession: async (id) => {
    await Sessions.delete(id)
    set((state) => ({
      sessions: state.sessions.filter((s) => s.session_id !== id),
      activeSession: state.activeSession?.session_id === id ? null : state.activeSession,
    }))
  },
}))
