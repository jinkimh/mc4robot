import { useState, useCallback, useEffect, useRef } from 'react'
import { StageD as StageDApi, Artifacts } from '../../api/pipeline'
import { useSessionStore } from '../../store/sessionStore'

interface SweepPreview {
  total_combinations: number
  total_experiments: number
  estimated_minutes: number
  dimensions: Record<string, unknown>
}

interface ArrivalTopic {
  name: string
  arrival: {
    T_min_us: number
  }
  burst: {
    max_messages: number
    window_ms: number
  }
  drop: {
    drop_rate_at_2x_load: number
  }
}

const RMW_OPTS = ['rmw_fastrtps_cpp', 'rmw_cyclonedds_cpp', 'rmw_connextdds']
const MSG_OPTS = ['Array1k', 'Array4k', 'Array16k', 'Array60k']
const RATE_OPTS = [10, 20, 50, 100]
const RELIABILITY_OPTS = ['reliable', 'best_effort']

export function StageDPanel() {
  const { activeSession, refreshActive } = useSessionStore()
  const sessionId = activeSession?.session_id ?? null
  const contextId = activeSession?.context_id ?? ''

  const [rmwList, setRmwList] = useState<string[]>(['rmw_fastrtps_cpp'])
  const [msgTypes, setMsgTypes] = useState<string[]>(['Array4k'])
  const [rates, setRates] = useState<number[]>([20])
  const [reliabilities, setReliabilities] = useState<string[]>(['reliable'])
  const [maxRuntime, setMaxRuntime] = useState(60)
  const [preview, setPreview] = useState<SweepPreview | null>(null)
  const [arrivalTopics, setArrivalTopics] = useState<ArrivalTopic[]>([])
  const [running, setRunning] = useState(false)
  const [llmLoading, setLlmLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [llmRationale, setLlmRationale] = useState<string | null>(null)
  const cancelledRef = useRef(false)
  const pollIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // Load preview when selections change
  useEffect(() => {
    if (!sessionId || !contextId) return
    StageDApi.sweepPreview(sessionId, {
      rmw_list: rmwList,
      msg_types: msgTypes,
      rates_hz: rates,
      reliabilities,
      max_runtime_sec: maxRuntime,
    })
      .then(p => setPreview(p as SweepPreview))
      .catch(() => {})
  }, [sessionId, rmwList, msgTypes, rates, reliabilities, maxRuntime])

  // Load arrival model if exists
  useEffect(() => {
    if (!sessionId) return
    Artifacts.get(sessionId, 'arrival_model.yaml')
      .then(data => {
        const a = data as { topics?: ArrivalTopic[] }
        if (a?.topics) setArrivalTopics(a.topics)
      })
      .catch(() => {})
  }, [sessionId])

  function toggle<T>(list: T[], setList: (v: T[]) => void, item: T) {
    setList(list.includes(item) ? list.filter(x => x !== item) : [...list, item])
  }

  const handleRun = useCallback(async () => {
    if (!sessionId || !contextId) return
    cancelledRef.current = false
    setRunning(true)
    setError(null)
    try {
      await StageDApi.run(sessionId, {
        rmw_list: rmwList,
        msg_types: msgTypes,
        rates_hz: rates,
        reliabilities,
        max_runtime_sec: maxRuntime,
      }, contextId)
      await new Promise<void>((resolve, reject) => {
        pollIntervalRef.current = setInterval(async () => {
          if (cancelledRef.current) {
            clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null; resolve(); return
          }
          try {
            const status = await StageDApi.status(sessionId)
            if (status.status === 'complete') {
              clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null; resolve()
            } else if (status.status === 'cancelled') {
              clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null; resolve()
            } else if (status.status === 'failed') {
              clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null
              reject(new Error(status.error ?? 'Stage D 실패'))
            }
          } catch (e) { clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null; reject(e) }
        }, 3000)
      })
      if (cancelledRef.current) return
      const data = await Artifacts.get(sessionId, 'arrival_model.yaml') as { topics?: ArrivalTopic[] }
      if (data?.topics) setArrivalTopics(data.topics)
      await refreshActive()
    } catch (e) {
      setError(e instanceof Error ? e.message : '알 수 없는 오류')
    } finally {
      setRunning(false)
    }
  }, [sessionId, contextId, rmwList, msgTypes, rates, reliabilities, maxRuntime, refreshActive])

  const handleCancel = useCallback(async () => {
    if (!sessionId || !running) return
    cancelledRef.current = true
    if (pollIntervalRef.current) { clearInterval(pollIntervalRef.current); pollIntervalRef.current = null }
    setRunning(false)
    setError(null)
    try { await StageDApi.cancel(sessionId) } catch {}
  }, [sessionId, running])

  const handleLlmRmw = useCallback(async () => {
    if (!sessionId) return
    setLlmLoading(true)
    try {
      const rec = await StageDApi.llmRmw(sessionId) as { recommended_rmw?: string; rationale?: string }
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
          <h2 className="text-sm font-semibold text-gray-700">Stage D — 통신 캘리브레이션</h2>
          <p className="text-xs text-gray-400">performance_test 스윕 → arrival_model.yaml</p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={handleLlmRmw}
            disabled={llmLoading || !sessionId || arrivalTopics.length === 0}
            className="text-xs border border-purple-300 text-purple-700 px-3 py-1 rounded hover:bg-purple-50 disabled:opacity-50"
          >
            {llmLoading ? 'LLM 분석 중...' : 'LLM RMW 추천'}
          </button>
          <button
            onClick={handleRun}
            disabled={running || !sessionId || !contextId || rmwList.length === 0}
            className="text-sm px-4 py-1.5 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2"
          >
            {running ? (
              <>
                <span className="inline-block w-3 h-3 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                실험 중...
              </>
            ) : '스윕 실행'}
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
          Stage D 실행에는 active context가 필요합니다. Stage B에서 context를 선택하세요.
        </div>
      )}

      <div className="flex-1 overflow-auto min-h-0 flex gap-4">
        {/* Sweep matrix configuration */}
        <div className="w-72 shrink-0 space-y-4">
          <div>
            <div className="text-xs font-medium text-gray-600 mb-1.5">RMW 구현체</div>
            <div className="space-y-1">
              {RMW_OPTS.map(r => (
                <label key={r} className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={rmwList.includes(r)}
                    onChange={() => toggle(rmwList, setRmwList, r)}
                  />
                  <span className="text-xs font-mono">{r}</span>
                </label>
              ))}
            </div>
          </div>

          <div>
            <div className="text-xs font-medium text-gray-600 mb-1.5">메시지 타입</div>
            <div className="grid grid-cols-2 gap-1">
              {MSG_OPTS.map(m => (
                <label key={m} className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={msgTypes.includes(m)}
                    onChange={() => toggle(msgTypes, setMsgTypes, m)}
                  />
                  <span className="text-xs">{m}</span>
                </label>
              ))}
            </div>
          </div>

          <div>
            <div className="text-xs font-medium text-gray-600 mb-1.5">Rate (Hz)</div>
            <div className="grid grid-cols-4 gap-1">
              {RATE_OPTS.map(r => (
                <label key={r} className="flex items-center gap-1 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={rates.includes(r)}
                    onChange={() => toggle(rates, setRates, r)}
                  />
                  <span className="text-xs">{r}</span>
                </label>
              ))}
            </div>
          </div>

          <div>
            <div className="text-xs font-medium text-gray-600 mb-1.5">Reliability</div>
            <div className="space-y-1">
              {RELIABILITY_OPTS.map(r => (
                <label key={r} className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={reliabilities.includes(r)}
                    onChange={() => toggle(reliabilities, setReliabilities, r)}
                  />
                  <span className="text-xs">{r}</span>
                </label>
              ))}
            </div>
          </div>

          <label className="block">
            <span className="text-xs text-gray-500">실험당 최대 시간 (초)</span>
            <input
              type="number" min={10} max={600}
              className="mt-1 block w-full border border-gray-300 rounded px-2 py-1 text-sm"
              value={maxRuntime}
              onChange={e => setMaxRuntime(Number(e.target.value))}
            />
          </label>

          {/* Preview */}
          {preview && (
            <div className="bg-blue-50 border border-blue-200 rounded-lg p-3 text-xs">
              <div className="font-medium text-blue-800 mb-1">스윕 미리보기</div>
              <div className="text-blue-700 space-y-0.5">
                <div>실험 수: <span className="font-mono">{preview.total_experiments}</span></div>
                <div>예상 시간: <span className="font-mono">~{preview.estimated_minutes}분</span></div>
              </div>
            </div>
          )}
        </div>

        {/* Results */}
        <div className="flex-1 space-y-4">
          {llmRationale && (
            <div className="bg-purple-50 border border-purple-200 rounded-lg p-3 text-xs text-purple-800">
              <div className="font-medium mb-1">LLM RMW 분석</div>
              {llmRationale}
            </div>
          )}

          {arrivalTopics.length > 0 ? (
            <div>
              <div className="text-xs font-medium text-gray-600 mb-2">Arrival Model 결과</div>
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-left text-gray-500 border-b border-gray-200">
                    <th className="py-1.5 pr-3 font-medium">토픽</th>
                    <th className="py-1.5 pr-3 font-medium">T_min (μs)</th>
                    <th className="py-1.5 pr-3 font-medium">Burst 수</th>
                    <th className="py-1.5 pr-3 font-medium">Burst 윈도우 (ms)</th>
                    <th className="py-1.5 font-medium">Drop rate (%)</th>
                  </tr>
                </thead>
                <tbody>
                  {arrivalTopics.map((t, i) => (
                    <tr key={t.name} className={`border-b border-gray-100 ${i % 2 === 0 ? 'bg-white' : 'bg-gray-50'}`}>
                      <td className="py-1 pr-3 font-mono text-gray-700 max-w-[180px] truncate" title={t.name}>
                        {t.name}
                      </td>
                      <td className="py-1 pr-3 font-mono">{(t.arrival?.T_min_us ?? 0).toFixed(0)}</td>
                      <td className="py-1 pr-3 font-mono">{t.burst?.max_messages ?? 0}</td>
                      <td className="py-1 pr-3 font-mono">{t.burst?.window_ms ?? 0}</td>
                      <td className={`py-1 font-mono ${(t.drop?.drop_rate_at_2x_load ?? 0) > 0 ? 'text-red-600' : 'text-green-600'}`}>
                        {((t.drop?.drop_rate_at_2x_load ?? 0) * 100).toFixed(1)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="flex items-center justify-center h-40 text-gray-400 text-sm border border-dashed border-gray-300 rounded-lg">
              스윕 실행 후 결과가 표시됩니다
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
