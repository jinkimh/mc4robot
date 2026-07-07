import { useState, useCallback, useEffect, useRef } from 'react'
import { GraphView } from './GraphView'
import { ChainEditor } from './ChainEditor'
import { QoSTable } from './QoSTable'
import { StageA as StageAApi, Artifacts } from '../../api/pipeline'
import { useSessionStore } from '../../store/sessionStore'
import type { GraphJson, ChainDef, TopicInfo } from '../../types'

type Tab = 'graph' | 'chains' | 'qos'

const EMPTY_GRAPH: GraphJson = { nodes: [], topics: [], services: [], meta: {} }

interface StageAPanelProps {
  onWorkspaceUploaded?: () => void
}

export function StageAPanel({ onWorkspaceUploaded }: StageAPanelProps) {
  const { activeSession, refreshActive } = useSessionStore()
  const sessionId = activeSession?.session_id ?? null
  const stageInfo = activeSession?.stages['A']

  const [wsPath, setWsPath] = useState(activeSession?.workspace_path ?? '')
  const [running, setRunning] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [useRuntime, setUseRuntime] = useState(true)
  const [includeCppScan, setIncludeCppScan] = useState(false)
  const [uploadPct, setUploadPct] = useState(0)
  const [llmLoading, setLlmLoading] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const cancelledRef = useRef(false)
  const pollIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const [tab, setTab] = useState<Tab>('graph')
  const [graph, setGraph] = useState<GraphJson>(EMPTY_GRAPH)
  const [chains, setChains] = useState<ChainDef[]>([])
  const [topics, setTopics] = useState<TopicInfo[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setWsPath(activeSession?.workspace_path ?? '')
  }, [activeSession?.session_id, activeSession?.workspace_path])

  // Load existing artifacts only when Stage A has produced outputs.
  useEffect(() => {
    if (!sessionId) return
    if (stageInfo?.status !== 'complete') {
      setGraph(EMPTY_GRAPH)
      setChains([])
      setTopics([])
      return
    }
    Promise.all([
      Artifacts.get(sessionId, 'graph.json').catch(() => null),
      Artifacts.get(sessionId, 'chains.yaml').catch(() => null),
    ]).then(([gRaw, cRaw]) => {
      if (gRaw) {
        const g = gRaw as GraphJson
        setGraph(g)
        setTopics(g.topics)
      }
      if (cRaw) {
        const c = cRaw as { chains: ChainDef[] }
        setChains(c.chains ?? [])
      }
    })
  }, [sessionId, stageInfo?.status])

  // build/, install/, log/, .git/, __pycache__ 등 제외
  const EXCLUDE_DIRS = new Set(['build', 'install', 'log', '.git', '__pycache__', '.pytest_cache', 'node_modules', '.venv', 'venv'])

  const handleFolderUpload = useCallback(async (e: React.ChangeEvent<HTMLInputElement>) => {
    const raw = e.target.files
    if (!raw || raw.length === 0 || !sessionId) return

    // 빌드 아티팩트 필터링
    const filtered = Array.from(raw).filter(file => {
      const rel = (file as File & { webkitRelativePath: string }).webkitRelativePath
      return !rel.split('/').some(part => EXCLUDE_DIRS.has(part))
    })

    if (filtered.length === 0) {
      setError('업로드할 소스 파일이 없습니다. (build/, install/, log/ 폴더가 모두 제외됨)')
      if (fileInputRef.current) fileInputRef.current.value = ''
      return
    }

    // FileList 대신 필터된 배열을 DataTransfer로 변환
    const dt = new DataTransfer()
    filtered.forEach(f => dt.items.add(f))

    setUploading(true)
    setUploadPct(0)
    setError(null)
    try {
      const result = await StageAApi.uploadWorkspace(sessionId, dt.files, setUploadPct)
      setWsPath(result.workspace_path)
      onWorkspaceUploaded?.()
      try {
        await refreshActive()
      } catch {
        // Upload already succeeded; keep UI responsive even if session refresh fails.
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '업로드 실패')
    } finally {
      setUploading(false)
      setUploadPct(0)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }, [sessionId, refreshActive, onWorkspaceUploaded])

  const handleScan = useCallback(async () => {
    if (!sessionId || !wsPath.trim()) return
    cancelledRef.current = false
    setRunning(true)
    setError(null)
    try {
      await StageAApi.scan(sessionId, {
        workspace_path: wsPath.trim(),
        use_runtime: useRuntime,
        include_cpp_scan: includeCppScan,
      })
      // Poll until done, error, or cancelled
      await new Promise<void>((resolve, reject) => {
        pollIntervalRef.current = setInterval(async () => {
          if (cancelledRef.current) {
            clearInterval(pollIntervalRef.current!)
            pollIntervalRef.current = null
            resolve()
            return
          }
          try {
            const status = await StageAApi.status(sessionId)
            if (status.status === 'complete') {
              clearInterval(pollIntervalRef.current!)
              pollIntervalRef.current = null
              resolve()
            } else if (status.status === 'cancelled') {
              clearInterval(pollIntervalRef.current!)
              pollIntervalRef.current = null
              resolve()
            } else if (status.status === 'failed') {
              clearInterval(pollIntervalRef.current!)
              pollIntervalRef.current = null
              reject(new Error(status.error ?? 'Stage A 실패'))
            }
          } catch (e) {
            clearInterval(pollIntervalRef.current!)
            pollIntervalRef.current = null
            reject(e)
          }
        }, 1500)
      })
      if (cancelledRef.current) return
      // Reload artifacts
      const [gRaw, cRaw] = await Promise.all([
        Artifacts.get(sessionId, 'graph.json'),
        Artifacts.get(sessionId, 'chains.yaml'),
      ])
      const g = gRaw as GraphJson
      setGraph(g)
      setTopics(g.topics)
      setChains((cRaw as { chains: ChainDef[] }).chains ?? [])
      await refreshActive()
    } catch (e) {
      setError(e instanceof Error ? e.message : '알 수 없는 오류')
    } finally {
      setRunning(false)
    }
  }, [sessionId, wsPath, useRuntime, includeCppScan, refreshActive])

  const handleCancel = useCallback(async () => {
    if (!sessionId || !running) return
    cancelledRef.current = true
    if (pollIntervalRef.current) {
      clearInterval(pollIntervalRef.current)
      pollIntervalRef.current = null
    }
    setRunning(false)
    setError(null)
    try { await StageAApi.cancel(sessionId) } catch {}
  }, [sessionId, running])

  const handleLlmChains = useCallback(async () => {
    if (!sessionId) return
    setLlmLoading(true)
    try {
      const result = await StageAApi.llmChains(sessionId)
      const suggestions = result as ChainDef[]
      // Merge: keep user chains, add llm suggestions not already present
      setChains(prev => {
        const existing = new Set(prev.map(c => c.id))
        const newOnes = suggestions.filter(s => !existing.has(s.id))
        return [...prev, ...newOnes]
      })
    } catch (e) {
      setError(e instanceof Error ? e.message : 'LLM 호출 실패')
    } finally {
      setLlmLoading(false)
    }
  }, [sessionId])

  const handleSaveChains = useCallback(async () => {
    if (!sessionId) return
    try {
      await Artifacts.put(sessionId, 'chains.yaml', { chains })
    } catch (e) {
      setError(e instanceof Error ? e.message : '저장 실패')
    }
  }, [sessionId, chains])

  const handleSaveQos = useCallback(async () => {
    if (!sessionId) return
    try {
      const contracts = topics.map((t) => ({
        topic: t.name,
        reliability: t.qos.reliability,
        durability: t.qos.durability,
        depth: t.qos.depth,
        deadline_ms: t.qos.deadline_ms,
        lifespan_ms: t.qos.lifespan_ms,
        keep_last: true,
      }))
      await Artifacts.put(sessionId, 'qos_contract.yaml', {
        version: '1.0',
        contracts,
        analysis_scope: {},
      })
    } catch (e) {
      setError(e instanceof Error ? e.message : '저장 실패')
    }
  }, [sessionId, topics])

  return (
    <div className="flex flex-col h-full gap-3">
      {/* Workspace input + scan button */}
      <div className="flex flex-col gap-1.5 shrink-0">
        <div className="flex items-center gap-2">
          {/* 숨겨진 폴더 선택 input */}
          <input
            ref={fileInputRef}
            type="file"
            multiple
            className="hidden"
            onChange={handleFolderUpload}
            {...({ webkitdirectory: '' } as React.InputHTMLAttributes<HTMLInputElement>)}
          />
          <input
            className="flex-1 text-sm border border-gray-300 rounded px-3 py-1.5 font-mono focus:outline-none focus:ring-2 focus:ring-blue-400"
            placeholder="/path/to/ros2_ws  (서버 경로 직접 입력 또는 아래 폴더 업로드 사용)"
            value={wsPath}
            onChange={e => setWsPath(e.target.value)}
            disabled={running || uploading}
          />
          <button
            onClick={() => fileInputRef.current?.click()}
            disabled={running || uploading || !sessionId}
            className="text-sm px-3 py-1.5 border border-gray-300 text-gray-700 rounded hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed whitespace-nowrap"
            title="build/, install/, log/ 는 자동으로 제외됩니다"
          >
            {uploading ? `업로드 ${uploadPct}%` : '폴더 업로드'}
          </button>
          <button
            onClick={handleScan}
            disabled={running || uploading || !wsPath.trim() || !sessionId}
            className="text-sm px-4 py-1.5 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2 whitespace-nowrap"
          >
            {running ? (
              <>
                <span className="inline-block w-3 h-3 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                스캔 중...
              </>
            ) : '워크스페이스 스캔'}
          </button>
          {running && (
            <button
              onClick={handleCancel}
              className="text-sm px-3 py-1.5 border border-red-300 text-red-600 rounded hover:bg-red-50 whitespace-nowrap"
            >
              취소
            </button>
          )}
          {stageInfo?.status === 'complete' && !running && (
            <span className="text-xs text-green-600 font-medium">완료</span>
          )}
        </div>
        <div className="flex items-center gap-4 text-xs text-gray-600">
          <label className="inline-flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={useRuntime}
              onChange={(e) => setUseRuntime(e.target.checked)}
              disabled={running || uploading}
            />
            런타임 ROS2 보강
          </label>
          <label className="inline-flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={includeCppScan}
              onChange={(e) => setIncludeCppScan(e.target.checked)}
              disabled={running || uploading}
            />
            C++ 콜백 파싱
          </label>
        </div>
        {/* 업로드 진행 바 */}
        {uploading && (
          <div className="w-full bg-gray-200 rounded-full h-1.5">
            <div
              className="bg-blue-500 h-1.5 rounded-full transition-all duration-200"
              style={{ width: `${uploadPct}%` }}
            />
          </div>
        )}
      </div>

      {error && (
        <div className="text-xs text-red-600 bg-red-50 border border-red-200 rounded px-3 py-2">
          {error}
        </div>
      )}

      {/* Tabs */}
      <div className="flex items-center gap-1 border-b border-gray-200 shrink-0">
        {(['graph', 'chains', 'qos'] as Tab[]).map(t => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-4 py-1.5 text-sm font-medium border-b-2 transition-colors ${
              tab === t
                ? 'border-blue-600 text-blue-600'
                : 'border-transparent text-gray-500 hover:text-gray-700'
            }`}
          >
            {t === 'graph' ? '그래프' : t === 'chains' ? '체인' : 'QoS'}
            {t === 'chains' && chains.length > 0 && (
              <span className="ml-1.5 text-xs bg-blue-100 text-blue-700 px-1.5 py-0.5 rounded-full">
                {chains.length}
              </span>
            )}
          </button>
        ))}

        <div className="flex-1" />

        {/* Action buttons per tab */}
        {tab === 'chains' && (
          <div className="flex gap-2 pb-1">
            <button
              onClick={handleLlmChains}
              disabled={llmLoading || !sessionId || graph.nodes.length === 0}
              className="text-xs px-3 py-1 border border-purple-300 text-purple-700 rounded hover:bg-purple-50 disabled:opacity-50"
            >
              {llmLoading ? 'LLM 추론 중...' : 'LLM 체인 추천'}
            </button>
            <button
              onClick={handleSaveChains}
              disabled={!sessionId}
              className="text-xs px-3 py-1 bg-green-600 text-white rounded hover:bg-green-700 disabled:opacity-50"
            >
              저장
            </button>
          </div>
        )}
        {tab === 'qos' && (
          <button
            onClick={handleSaveQos}
            disabled={!sessionId}
            className="text-xs px-3 py-1 bg-green-600 text-white rounded hover:bg-green-700 disabled:opacity-50 mb-1"
          >
            QoS 저장
          </button>
        )}
      </div>

      {/* Tab content */}
      <div className="flex-1 overflow-hidden min-h-0">
        {tab === 'graph' && <GraphView graph={graph} />}
        {tab === 'chains' && <ChainEditor chains={chains} onChange={setChains} />}
        {tab === 'qos' && <QoSTable topics={topics} onUpdate={setTopics} />}
      </div>
    </div>
  )
}
