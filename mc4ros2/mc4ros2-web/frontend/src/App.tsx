import { useCallback, useEffect, useRef, useState } from 'react'
import { StageTopNav } from './components/layout/StageTopNav'
import { LogPanel } from './components/layout/LogPanel'
import { WorkspaceBrowser } from './components/layout/WorkspaceBrowser'
import { FilePreviewPane } from './components/layout/FilePreviewPane'
import { RqtGraphPane } from './components/layout/RqtGraphPane'
import { useSessionStore } from './store/sessionStore'
import { useWebSocket } from './ws/useWebSocket'
import { StageAPanel } from './stages/StageA'
import { StageBPanel } from './stages/StageB'
import { StageCPanel } from './stages/StageC'
import { StageDPanel } from './stages/StageD'
import { ExportPanel } from './stages/Export'

type StageKey = 'A' | 'B' | 'C' | 'D' | 'export'
type ResizeTarget = 'left' | 'right'

const MIN_LEFT_PANE = 180
const MIN_MIDDLE_PANE = 220
const MIN_RIGHT_PANE = 320
const STAGE_B_PREF_LEFT_PANE = 220
const STAGE_B_PREF_RIGHT_PANE = 640

function StagePanel({
  stage,
  onWorkspaceUploaded,
}: {
  stage: StageKey
  onWorkspaceUploaded: () => void
}) {
  switch (stage) {
    case 'A':      return <StageAPanel onWorkspaceUploaded={onWorkspaceUploaded} />
    case 'B':      return <StageBPanel />
    case 'C':      return <StageCPanel />
    case 'D':      return <StageDPanel />
    case 'export': return <ExportPanel />
  }
}

export default function App() {
  const { sessions, activeSession, fetchSessions, createSession, setActiveSession } = useSessionStore()
  const [activeStage, setActiveStage] = useState<StageKey>('A')
  const [workspaceRefreshTick, setWorkspaceRefreshTick] = useState(0)
  const [selectedWorkspacePath, setSelectedWorkspacePath] = useState('')
  const [leftPaneWidth, setLeftPaneWidth] = useState(300)
  const [rightPaneWidth, setRightPaneWidth] = useState(520)
  const [sessionError, setSessionError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const layoutRef = useRef<HTMLDivElement | null>(null)
  const stageBLayoutAppliedRef = useRef(false)
  const { logs, isConnected, clearLogs } = useWebSocket(activeSession?.session_id ?? null)

  useEffect(() => {
    fetchSessions()
  }, [fetchSessions])

  useEffect(() => {
    setSelectedWorkspacePath('')
  }, [activeSession?.session_id])

  const clampLayout = useCallback((left: number, right: number) => {
    const rect = layoutRef.current?.getBoundingClientRect()
    if (!rect) return { left, right }
    const total = rect.width
    let nextLeft = Math.max(MIN_LEFT_PANE, left)
    let nextRight = Math.max(MIN_RIGHT_PANE, right)

    const maxLeft = Math.max(MIN_LEFT_PANE, total - nextRight - MIN_MIDDLE_PANE)
    nextLeft = Math.min(nextLeft, maxLeft)

    const maxRight = Math.max(MIN_RIGHT_PANE, total - nextLeft - MIN_MIDDLE_PANE)
    nextRight = Math.min(nextRight, maxRight)

    if (nextLeft + nextRight + MIN_MIDDLE_PANE > total) {
      const overflow = nextLeft + nextRight + MIN_MIDDLE_PANE - total
      const reducibleRight = Math.max(0, nextRight - MIN_RIGHT_PANE)
      const reduceRight = Math.min(overflow, reducibleRight)
      nextRight -= reduceRight
      const remain = overflow - reduceRight
      if (remain > 0) nextLeft = Math.max(MIN_LEFT_PANE, nextLeft - remain)
    }

    return { left: nextLeft, right: nextRight }
  }, [])

  const startResize = useCallback((target: ResizeTarget) => (e: React.MouseEvent<HTMLDivElement>) => {
    e.preventDefault()
    const onMove = (ev: MouseEvent) => {
      const rect = layoutRef.current?.getBoundingClientRect()
      if (!rect) return
      if (target === 'left') {
        const proposedLeft = ev.clientX - rect.left
        const next = clampLayout(proposedLeft, rightPaneWidth)
        setLeftPaneWidth(next.left)
      } else {
        const proposedRight = rect.right - ev.clientX
        const next = clampLayout(leftPaneWidth, proposedRight)
        setRightPaneWidth(next.right)
      }
    }
    const onUp = () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
  }, [clampLayout, leftPaneWidth, rightPaneWidth])

  useEffect(() => {
    const onResize = () => {
      const next = clampLayout(leftPaneWidth, rightPaneWidth)
      setLeftPaneWidth(next.left)
      setRightPaneWidth(next.right)
    }
    onResize()
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [clampLayout, leftPaneWidth, rightPaneWidth])

  useEffect(() => {
    if (activeStage === 'B') {
      if (stageBLayoutAppliedRef.current) return
      const next = clampLayout(
        Math.min(leftPaneWidth, STAGE_B_PREF_LEFT_PANE),
        Math.max(rightPaneWidth, STAGE_B_PREF_RIGHT_PANE),
      )
      setLeftPaneWidth(next.left)
      setRightPaneWidth(next.right)
      stageBLayoutAppliedRef.current = true
      return
    }
    stageBLayoutAppliedRef.current = false
  }, [activeStage, clampLayout, leftPaneWidth, rightPaneWidth])

  async function handleNewSession() {
    setCreating(true)
    setSessionError(null)
    try {
      const name = `session-${new Date().toISOString().slice(0, 19).replace('T', '_')}`
      await createSession(name)
    } catch (e) {
      setSessionError(e instanceof Error ? e.message : '세션 생성 실패 — 백엔드 연결을 확인하세요')
    } finally {
      setCreating(false)
    }
  }

  return (
    <div className="flex h-screen bg-white overflow-hidden flex-col">
      {/* Top bar */}
      <header className="flex items-center justify-between px-4 py-2 border-b border-gray-200 bg-white shrink-0">
        <div className="flex items-center gap-3">
          <span className="text-sm font-semibold text-gray-700">MC4ROS2 Pipeline</span>
          <span className="text-xs text-gray-400">Stage A–D → Stage E (UPPAAL/TChecker)</span>
          {activeSession && (
            <span className="text-xs text-gray-500">준비도 {activeSession.readiness_pct}%</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          {sessionError && (
            <span className="text-xs text-red-600 bg-red-50 border border-red-200 rounded px-2 py-1 max-w-xs truncate">
              {sessionError}
            </span>
          )}
          <select
            className="text-xs border border-gray-300 rounded px-2 py-1"
            value={activeSession?.session_id ?? ''}
            onChange={(e) => {
              setSessionError(null)
              const s = sessions.find((s) => s.session_id === e.target.value)
              if (s) setActiveSession(s)
            }}
          >
            <option value="">세션 선택...</option>
            {sessions.map((s) => (
              <option key={s.session_id} value={s.session_id}>
                {s.name ?? s.session_id.slice(0, 8)} ({s.readiness_pct}%)
              </option>
            ))}
          </select>
          <button
            onClick={handleNewSession}
            disabled={creating}
            className="text-xs bg-blue-600 text-white px-3 py-1 rounded hover:bg-blue-700 transition-colors disabled:opacity-50"
          >
            {creating ? '생성 중...' : '+ 새 세션'}
          </button>
        </div>
      </header>

      {/* Horizontal stage menu */}
      <StageTopNav
        session={activeSession}
        activeStage={activeStage}
        onStageSelect={(s) => setActiveStage(s as StageKey)}
      />

      {/* Main area: explorer + preview + tools/result */}
      <div ref={layoutRef} className="flex flex-1 overflow-hidden">
        <WorkspaceBrowser
          sessionId={activeSession?.session_id ?? null}
          refreshToken={`${activeSession?.updated_at ?? ''}:${workspaceRefreshTick}`}
          selectedPath={selectedWorkspacePath}
          onSelectPath={setSelectedWorkspacePath}
          widthPx={leftPaneWidth}
        />

        <div
          className="w-1 shrink-0 cursor-col-resize bg-gray-100 hover:bg-blue-300 active:bg-blue-400 transition-colors"
          onMouseDown={startResize('left')}
          title="패널 폭 조절"
          role="separator"
          aria-orientation="vertical"
          aria-label="좌측 패널 크기 조절"
        />

        <div className="flex-1 min-w-0 overflow-hidden bg-white">
          {activeStage === 'B' ? (
            <div className="h-full grid grid-rows-[minmax(0,1fr)_minmax(220px,42%)]">
              <div className="min-h-0 overflow-hidden">
                <FilePreviewPane
                  sessionId={activeSession?.session_id ?? null}
                  relPath={selectedWorkspacePath}
                />
              </div>
              <div className="min-h-0 border-t border-gray-200">
                <RqtGraphPane
                  sessionId={activeSession?.session_id ?? null}
                  contextId={activeSession?.context_id ?? null}
                />
              </div>
            </div>
          ) : (
            <div className="h-full min-h-0 overflow-hidden">
              <FilePreviewPane
                sessionId={activeSession?.session_id ?? null}
                relPath={selectedWorkspacePath}
              />
            </div>
          )}
        </div>

        <div
          className="w-1 shrink-0 cursor-col-resize bg-gray-100 hover:bg-blue-300 active:bg-blue-400 transition-colors"
          onMouseDown={startResize('right')}
          title="패널 폭 조절"
          role="separator"
          aria-orientation="vertical"
          aria-label="우측 패널 크기 조절"
        />

        <div
          className="shrink-0 flex flex-col overflow-hidden border-l border-gray-200"
          style={{ width: `${rightPaneWidth}px` }}
        >
          <main className="flex-1 overflow-auto p-4">
            {!activeSession ? (
              <div className="flex flex-col items-center justify-center h-full text-gray-400">
                <div className="text-5xl mb-4">🤖</div>
                <div className="text-xl font-medium text-gray-600">MC4ROS2 파이프라인</div>
                <div className="text-sm mt-2 mb-6">새 세션을 생성하거나 기존 세션을 선택하세요</div>
                {sessionError && (
                  <div className="text-sm text-red-600 bg-red-50 border border-red-200 rounded px-4 py-2 mb-4 max-w-md text-center">
                    {sessionError}
                    <div className="text-xs text-gray-500 mt-1">
                      백엔드 실행: <code className="font-mono">uvicorn app.main:app --port 8000</code>
                    </div>
                  </div>
                )}
                <button
                  onClick={handleNewSession}
                  disabled={creating}
                  className="bg-blue-600 text-white px-6 py-2 rounded-lg hover:bg-blue-700 text-sm disabled:opacity-50"
                >
                  {creating ? '생성 중...' : '+ 새 세션 시작'}
                </button>
              </div>
            ) : (
              <StagePanel
                stage={activeStage}
                onWorkspaceUploaded={() => {
                  setWorkspaceRefreshTick((v) => v + 1)
                  setSelectedWorkspacePath('')
                }}
              />
            )}
          </main>

          <LogPanel logs={logs} isConnected={isConnected} onClear={clearLogs} />
        </div>
      </div>
    </div>
  )
}
