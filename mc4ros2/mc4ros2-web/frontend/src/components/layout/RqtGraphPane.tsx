import { useCallback, useEffect, useState } from 'react'
import { StageA as StageAApi } from '../../api/pipeline'
import { Contexts } from '../../api/contexts'

interface RqtGraphPaneProps {
  sessionId: string | null
  contextId?: string | null
}

export function RqtGraphPane({ sessionId, contextId = null }: RqtGraphPaneProps) {
  const [running, setRunning] = useState(false)
  const [pid, setPid] = useState<number | null>(null)
  const [domainId, setDomainId] = useState(0)
  const [loadingStatus, setLoadingStatus] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!contextId) return
    Contexts.get(contextId)
      .then((ctx) => {
        setDomainId(ctx.ros_domain_id ?? 0)
      })
      .catch(() => {})
  }, [contextId])

  const refreshStatus = useCallback(async () => {
    if (!sessionId) {
      setRunning(false)
      setPid(null)
      return
    }
    setLoadingStatus(true)
    try {
      const s = await StageAApi.rqtGraphStatus(sessionId)
      setRunning(Boolean(s.running))
      setPid(s.pid ?? null)
    } catch (e) {
      setRunning(false)
      setPid(null)
      setError(e instanceof Error ? e.message : 'rqt_graph 상태 조회 실패')
    } finally {
      setLoadingStatus(false)
    }
  }, [sessionId])

  useEffect(() => {
    refreshStatus().catch(() => {})
    if (!sessionId) return
    const id = setInterval(() => {
      refreshStatus().catch(() => {})
    }, 3000)
    return () => clearInterval(id)
  }, [sessionId, refreshStatus])

  const launch = useCallback(async () => {
    if (!sessionId) return
    setBusy(true)
    setError(null)
    try {
      const res = await StageAApi.launchRqtGraph(sessionId, domainId)
      setRunning(true)
      setPid((res as { pid?: number }).pid ?? null)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'rqt_graph 실행 실패')
    } finally {
      setBusy(false)
    }
  }, [sessionId, domainId])

  const stop = useCallback(async () => {
    if (!sessionId) return
    setBusy(true)
    setError(null)
    try {
      await StageAApi.stopRqtGraph(sessionId)
      setRunning(false)
      setPid(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'rqt_graph 종료 실패')
    } finally {
      setBusy(false)
    }
  }, [sessionId])

  return (
    <section className="h-full flex flex-col overflow-hidden bg-white">
      <div className="h-10 shrink-0 border-b border-gray-200 bg-gray-50 px-3 flex items-center justify-between">
        <div className="text-sm font-medium text-gray-700">rqt_graph (Stage B Runtime)</div>
        <button
          onClick={() => refreshStatus().catch(() => {})}
          disabled={!sessionId || loadingStatus}
          className="text-xs border border-gray-300 rounded px-2 py-0.5 hover:bg-white disabled:opacity-50"
        >
          {loadingStatus ? '조회 중...' : '새로고침'}
        </button>
      </div>
      <div className="flex-1 overflow-auto p-3 text-xs">
        {!sessionId && (
          <div className="text-gray-400">세션을 먼저 선택하세요.</div>
        )}
        {sessionId && (
          <>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-gray-600">ROS_DOMAIN_ID</span>
              <input
                type="number"
                min={0}
                max={232}
                value={domainId}
                onChange={(e) => setDomainId(Number(e.target.value))}
                disabled={busy || running}
                className="w-16 border border-gray-300 rounded px-1.5 py-1 text-center disabled:opacity-50"
              />
              <button
                onClick={() => launch().catch(() => {})}
                disabled={busy || running}
                className="px-2.5 py-1 border border-indigo-300 text-indigo-700 rounded hover:bg-indigo-50 disabled:opacity-50"
              >
                rqt_graph 열기
              </button>
              <button
                onClick={() => stop().catch(() => {})}
                disabled={busy || !running}
                className="px-2.5 py-1 border border-indigo-300 text-indigo-700 rounded hover:bg-indigo-50 disabled:opacity-50"
              >
                rqt_graph 종료
              </button>
            </div>
            <div className="mt-2 text-gray-500">
              상태: {running ? `실행 중${pid ? ` (pid ${pid})` : ''}` : '중지'}
              <span className="mx-1">·</span>
              domain={domainId}
            </div>
            <div className="mt-2 text-gray-500">
              rqt_graph 창은 브라우저 내부가 아니라 시스템 GUI(X11/Wayland)에 표시됩니다.
            </div>
            {error && (
              <div className="mt-2 text-red-700 bg-red-50 border border-red-200 rounded px-2 py-1.5">
                {error}
              </div>
            )}
          </>
        )}
      </div>
    </section>
  )
}

