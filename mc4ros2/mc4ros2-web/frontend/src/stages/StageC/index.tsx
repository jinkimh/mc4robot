import { useState, useCallback, useEffect, useRef } from 'react'
import { StageC as StageCApi, Artifacts } from '../../api/pipeline'
import { useSessionStore } from '../../store/sessionStore'
import { CallbackHistogram } from './CallbackHistogram'
import { E2ECdfChart } from './E2ECdfChart'
import type { BoundingPolicy, DistributionData, E2EResult } from '../../types'

type Tab = 'histogram' | 'e2e' | 'policy'

const DEFAULT_POLICY: BoundingPolicy = {
  percentile: 99.9,
  margin_pct: 10,
  outlier_removal: 'IQR',
  min_samples: 1000,
}

export function StageCPanel() {
  const { activeSession, refreshActive } = useSessionStore()
  const sessionId = activeSession?.session_id ?? null
  const contextId = activeSession?.context_id ?? ''

  const [tab, setTab] = useState<Tab>('histogram')
  const [policy, setPolicy] = useState<BoundingPolicy>(DEFAULT_POLICY)
  const [running, setRunning] = useState(false)
  const [llmLoading, setLlmLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const cancelledRef = useRef(false)
  const pollIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const [distributions, setDistributions] = useState<DistributionData[]>([])
  const [e2eResults, setE2eResults] = useState<E2EResult[]>([])
  const [selectedCallback, setSelectedCallback] = useState<number>(0)
  const [llmRationale, setLlmRationale] = useState<string | null>(null)
  const [leftPaneWidth, setLeftPaneWidth] = useState(260)
  const splitContainerRef = useRef<HTMLDivElement | null>(null)
  const resizingRef = useRef(false)

  useEffect(() => {
    if (!sessionId || !contextId) return
    StageCApi.distributions(sessionId)
      .then(d => setDistributions(d as DistributionData[]))
      .catch(() => {})
    Artifacts.get(sessionId, 'tasks.yaml')
      .then(data => {
        const t = data as { chains_e2e?: E2EResult[] }
        if (t?.chains_e2e) {
          setE2eResults(t.chains_e2e)
        }
      })
      .catch(() => {})
  }, [sessionId])

  useEffect(() => {
    if (distributions.length === 0) {
      setSelectedCallback(0)
      return
    }
    if (selectedCallback >= distributions.length) {
      setSelectedCallback(0)
    }
  }, [distributions, selectedCallback])

  useEffect(() => {
    const onMove = (ev: MouseEvent) => {
      if (!resizingRef.current || !splitContainerRef.current) return
      const rect = splitContainerRef.current.getBoundingClientRect()
      const minLeft = 180
      const minRight = 360
      const maxLeft = Math.max(minLeft, rect.width - minRight)
      const next = ev.clientX - rect.left
      const clamped = Math.max(minLeft, Math.min(maxLeft, next))
      setLeftPaneWidth(clamped)
    }
    const onUp = () => {
      if (!resizingRef.current) return
      resizingRef.current = false
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    return () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }
  }, [])

  const startResize = useCallback((ev: { preventDefault: () => void }) => {
    ev.preventDefault()
    resizingRef.current = true
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
  }, [])

  const handleRun = useCallback(async () => {
    if (!sessionId || !contextId) return
    cancelledRef.current = false
    setRunning(true)
    setError(null)
    try {
      await StageCApi.run(sessionId, policy, contextId)
      await new Promise<void>((resolve, reject) => {
        pollIntervalRef.current = setInterval(async () => {
          if (cancelledRef.current) {
            clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null; resolve(); return
          }
          try {
            const status = await StageCApi.status(sessionId)
            if (status.status === 'complete') {
              clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null; resolve()
            } else if (status.status === 'cancelled') {
              clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null; resolve()
            } else if (status.status === 'failed') {
              clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null
              reject(new Error(status.error ?? 'Stage C 실패'))
            }
          } catch (e) { clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null; reject(e) }
        }, 2000)
      })
      if (cancelledRef.current) return
      const [dists, tasks] = await Promise.all([
        StageCApi.distributions(sessionId),
        Artifacts.get(sessionId, 'tasks.yaml'),
      ])
      setDistributions(dists as DistributionData[])
      const t = tasks as { chains_e2e?: E2EResult[] }
      if (t?.chains_e2e) {
        setE2eResults(t.chains_e2e)
      }
      await refreshActive()
    } catch (e) {
      setError(e instanceof Error ? e.message : '알 수 없는 오류')
    } finally {
      setRunning(false)
    }
  }, [sessionId, contextId, policy, refreshActive])

  const handleCancel = useCallback(async () => {
    if (!sessionId || !running) return
    cancelledRef.current = true
    if (pollIntervalRef.current) { clearInterval(pollIntervalRef.current); pollIntervalRef.current = null }
    setRunning(false)
    setError(null)
    try { await StageCApi.cancel(sessionId) } catch {}
  }, [sessionId, running])

  const handleLlmPolicy = useCallback(async () => {
    if (!sessionId) return
    setLlmLoading(true)
    try {
      const rec = await StageCApi.llmPolicy(sessionId) as {
        percentile?: number
        margin_pct?: number
        rationale?: string
      }
      if (rec.percentile) setPolicy(p => ({ ...p, percentile: rec.percentile! }))
      if (rec.margin_pct) setPolicy(p => ({ ...p, margin_pct: rec.margin_pct! }))
      if (rec.rationale) setLlmRationale(rec.rationale)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'LLM 호출 실패')
    } finally {
      setLlmLoading(false)
    }
  }, [sessionId])

  return (
    <div className="flex flex-col h-full gap-3">
      {/* Header */}
      <div className="flex items-center justify-between shrink-0">
        <div>
          <h2 className="text-sm font-semibold text-gray-700">Stage C — 상한 추정</h2>
          <p className="text-xs text-gray-400">콜백 실행 시간 분포 분석 → tasks.yaml 생성</p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={handleLlmPolicy}
            disabled={llmLoading || !sessionId}
            className="text-xs border border-purple-300 text-purple-700 px-3 py-1 rounded hover:bg-purple-50 disabled:opacity-50"
          >
            {llmLoading ? 'LLM 분석 중...' : 'LLM 정책 추천'}
          </button>
          <button
            onClick={handleRun}
            disabled={running || !sessionId || !contextId}
            className="text-sm px-4 py-1.5 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2"
          >
            {running ? (
              <>
                <span className="inline-block w-3 h-3 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                분석 중...
              </>
            ) : '상한 추정 실행'}
          </button>
          {running && (
            <button
              onClick={handleCancel}
              className="text-sm px-3 py-1.5 border border-red-300 text-red-600 rounded hover:bg-red-50"
            >
              취소
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="text-xs text-red-600 bg-red-50 border border-red-200 rounded px-3 py-2 shrink-0">
          {error}
        </div>
      )}
      {!contextId && (
        <div className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded px-3 py-2 shrink-0">
          Stage C 실행에는 active context가 필요합니다. Stage B에서 context를 선택하세요.
        </div>
      )}

      {/* Tabs */}
      <div className="flex items-center gap-1 border-b border-gray-200 shrink-0">
        {(['histogram', 'e2e', 'policy'] as Tab[]).map(t => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-4 py-1.5 text-sm font-medium border-b-2 transition-colors ${
              tab === t
                ? 'border-blue-600 text-blue-600'
                : 'border-transparent text-gray-500 hover:text-gray-700'
            }`}
          >
            {t === 'histogram' ? 'Callback 분포' : t === 'e2e' ? 'E2E CDF' : '상한화 정책'}
          </button>
        ))}
      </div>

      {/* Content */}
      <div className="flex-1 overflow-hidden min-h-0">
        {tab === 'histogram' && (
          <div ref={splitContainerRef} className="flex h-full min-h-0 overflow-hidden">
            {/* Callback list */}
            <div
              className="shrink-0 overflow-y-auto space-y-1 border-r border-gray-200 pr-2"
              style={{ width: `${leftPaneWidth}px` }}
            >
              {distributions.length === 0 && (
                <div className="text-xs text-gray-400 py-4 text-center">실행 후 표시됩니다</div>
              )}
              {distributions.map((d, i) => (
                <button
                  key={d.callback_id}
                  onClick={() => setSelectedCallback(i)}
                  className={`w-full text-left px-2 py-1.5 rounded text-xs transition-colors ${
                    i === selectedCallback ? 'bg-blue-100 text-blue-800' : 'hover:bg-gray-100 text-gray-600'
                  }`}
                >
                  <div className="font-mono truncate" title={d.callback_name}>{d.callback_name}</div>
                  <div className="text-[11px] text-gray-400 font-mono truncate" title={d.node_name ?? 'unknown'}>
                    {d.node_name ?? 'unknown'}
                  </div>
                  <div className="text-gray-400">{d.C_wc_us.toFixed(0)} μs</div>
                </button>
              ))}
            </div>
            <div
              className="group relative w-2 shrink-0 cursor-col-resize"
              onMouseDown={startResize}
              role="separator"
              aria-orientation="vertical"
              aria-label="Stage C 패널 너비 조절"
            >
              <div className="absolute inset-y-0 left-1/2 -translate-x-1/2 w-px bg-gray-200 group-hover:bg-blue-400" />
            </div>
            {/* Chart */}
            <div className="flex-1 min-w-0 pl-2">
              {distributions[selectedCallback] ? (
                <CallbackHistogram data={distributions[selectedCallback]} />
              ) : (
                <div className="flex items-center justify-center h-full text-gray-400 text-sm">
                  상한 추정을 실행하세요
                </div>
              )}
            </div>
          </div>
        )}

        {tab === 'e2e' && <E2ECdfChart results={e2eResults} />}

        {tab === 'policy' && (
          <div className="max-w-sm space-y-4">
            {llmRationale && (
              <div className="bg-purple-50 border border-purple-200 rounded-lg p-3 text-xs text-purple-800">
                <div className="font-medium mb-1">LLM 추천 근거</div>
                {llmRationale}
              </div>
            )}
            <label className="block">
              <span className="text-xs text-gray-500">Percentile</span>
              <div className="flex items-center gap-2 mt-1">
                <input
                  type="range" min={95} max={99.99} step={0.01}
                  className="flex-1"
                  value={policy.percentile}
                  onChange={e => setPolicy(p => ({ ...p, percentile: Number(e.target.value) }))}
                />
                <span className="text-sm font-mono w-14 text-right">{policy.percentile}%</span>
              </div>
            </label>
            <label className="block">
              <span className="text-xs text-gray-500">마진 (%)</span>
              <div className="flex items-center gap-2 mt-1">
                <input
                  type="range" min={0} max={50} step={1}
                  className="flex-1"
                  value={policy.margin_pct}
                  onChange={e => setPolicy(p => ({ ...p, margin_pct: Number(e.target.value) }))}
                />
                <span className="text-sm font-mono w-10 text-right">{policy.margin_pct}%</span>
              </div>
            </label>
            <label className="block">
              <span className="text-xs text-gray-500">이상치 제거</span>
              <select
                className="mt-1 block w-full border border-gray-300 rounded px-2 py-1.5 text-sm"
                value={policy.outlier_removal}
                onChange={e => setPolicy(p => ({ ...p, outlier_removal: e.target.value as BoundingPolicy['outlier_removal'] }))}
              >
                <option value="IQR">IQR (사분위수)</option>
                <option value="3sigma">3σ (표준편차)</option>
                <option value="none">없음</option>
              </select>
            </label>
            <label className="block">
              <span className="text-xs text-gray-500">최소 샘플 수</span>
              <input
                type="number" min={100} max={100000}
                className="mt-1 block w-full border border-gray-300 rounded px-2 py-1.5 text-sm"
                value={policy.min_samples}
                onChange={e => setPolicy(p => ({ ...p, min_samples: Number(e.target.value) }))}
              />
            </label>
          </div>
        )}
      </div>
    </div>
  )
}
