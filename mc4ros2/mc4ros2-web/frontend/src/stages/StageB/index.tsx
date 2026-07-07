import { useState, useCallback, useRef, useEffect } from 'react'
import { StageB as StageBApi } from '../../api/pipeline'
import { Contexts } from '../../api/contexts'
import { Sessions } from '../../api/sessions'
import { Terminals } from '../../api/terminals'
import { Runs } from '../../api/runs'
import { ExecutionArchitectureGraph } from './ExecutionArchitectureGraph'
import { useSessionStore } from '../../store/sessionStore'
import type {
  ExecutionContext,
  PreflightResult,
  RunInfo,
  RunProfile,
  ScenarioConfig,
  StageBExecutionGraphPayload,
  StageBScenarioStats,
  TerminalInfo,
  TracepointPreset,
} from '../../types'

type ActivePreset = Exclude<TracepointPreset, 'full'>

const PRESETS: { key: ActivePreset; label: string; desc: string }[] = [
  { key: 'callback_wcet', label: 'Callback WCET', desc: 'callback + node/subscription/timer owner 매핑' },
  { key: 'executor_queue', label: 'Executor Queue', desc: 'executor_get_next_ready + execute' },
  { key: 'dds_latency', label: 'DDS Latency', desc: 'DDS write/take 이벤트' },
]

const DEFAULT_SCENARIO: ScenarioConfig = {
  name: 'baseline',
  duration_sec: 30,
  warmup_sec: 5,
  load: { stress_cpu_percent: 0, extra_publishers: [] },
  tracepoint_preset: 'callback_wcet',
}

type TraceSummary = {
  scenario: string
  size_mb: number
  trace_path: string
  tracepoint_preset?: string
  tracepoint_count?: number
  node_snapshot_at?: string
  observed_nodes?: string[]
  observed_node_count?: number
}

type StageBRunResponse = {
  status: string
  session_id: string
  scenario_count: number
  context_id?: string | null
  preflight_mode?: 'none' | 'disabled' | 'ran' | 'cached'
  preflight_checked_at?: string | null
  preflight_checks?: Record<string, string>
  preflight_ttl_sec?: number
  preflight_event_id?: string
}

type PreflightHistoryEvent = {
  event_id: string
  recorded_at: string
  session_id: string
  context_id?: string | null
  context_name?: string | null
  context_status_before?: string | null
  auto_preflight: boolean
  allow_cached_preflight: boolean
  preflight_ttl_sec: number
  preflight_mode: 'none' | 'disabled' | 'ran' | 'cached'
  preflight_checked_at?: string | null
  result_status: 'ready' | 'invalid' | 'skipped'
  checks: Record<string, string>
  messages: string[]
  failed_checks: string[]
  run_started: boolean
  error?: string | null
}
type ResultView = ActivePreset

function presetLabel(key?: string): string {
  if (!key) return 'Unknown'
  const hit = PRESETS.find((p) => p.key === key)
  if (hit) return hit.label
  if (key === 'custom') return 'Custom'
  if (key === 'unknown') return 'Unknown'
  return key
}

interface ScenarioItemProps {
  scenario: ScenarioConfig
  idx: number
  onChange: (idx: number, s: ScenarioConfig) => void
  onDelete: (idx: number) => void
}

function ScenarioItem({ scenario, idx, onChange, onDelete }: ScenarioItemProps) {
  function set<K extends keyof ScenarioConfig>(k: K, v: ScenarioConfig[K]) {
    onChange(idx, { ...scenario, [k]: v })
  }

  return (
    <div className="border border-gray-200 rounded-lg p-3 bg-white">
      <div className="flex items-center justify-between mb-3">
        <input
          className="text-sm font-medium border-0 border-b border-transparent hover:border-gray-300 focus:border-blue-400 focus:outline-none px-1"
          value={scenario.name}
          onChange={e => set('name', e.target.value)}
        />
        <button
          onClick={() => onDelete(idx)}
          className="text-xs text-red-400 hover:text-red-600 px-2 py-0.5 hover:bg-red-50 rounded"
        >
          삭제
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3 mb-3">
        <label className="block">
          <span className="text-xs text-gray-500">수집 시간 (초)</span>
          <input
            type="number"
            min={5} max={300}
            className="mt-1 block w-full border border-gray-300 rounded px-2 py-1 text-sm"
            value={scenario.duration_sec}
            onChange={e => set('duration_sec', Number(e.target.value))}
          />
        </label>
        <label className="block">
          <span className="text-xs text-gray-500">워밍업 (초)</span>
          <input
            type="number"
            min={0} max={60}
            className="mt-1 block w-full border border-gray-300 rounded px-2 py-1 text-sm"
            value={scenario.warmup_sec}
            onChange={e => set('warmup_sec', Number(e.target.value))}
          />
        </label>
      </div>

      <div className="mb-3">
        <span className="text-xs text-gray-500 block mb-1">트레이스포인트 프리셋</span>
        <div className="grid grid-cols-2 gap-1.5">
          {PRESETS.map(p => (
            <label key={p.key} className="flex items-start gap-2 cursor-pointer">
              <input
                type="radio"
                name={`preset-${idx}`}
                value={p.key}
                checked={scenario.tracepoint_preset === p.key}
                onChange={() => set('tracepoint_preset', p.key)}
                className="mt-0.5"
              />
              <div>
                <div className="text-xs font-medium">{p.label}</div>
                <div className="text-xs text-gray-400">{p.desc}</div>
              </div>
            </label>
          ))}
        </div>
      </div>

      <label className="block">
        <span className="text-xs text-gray-500">CPU 부하 (%, stress-ng)</span>
        <div className="flex items-center gap-2 mt-1">
          <input
            type="range"
            min={0} max={100} step={10}
            className="flex-1"
            value={scenario.load.stress_cpu_percent}
            onChange={e => set('load', { ...scenario.load, stress_cpu_percent: Number(e.target.value) })}
          />
          <span className="text-xs font-mono w-8 text-right">{scenario.load.stress_cpu_percent}%</span>
        </div>
      </label>
    </div>
  )
}

export function StageBPanel() {
  const { activeSession, refreshActive } = useSessionStore()
  const sessionId = activeSession?.session_id ?? null

  const [scenarios, setScenarios] = useState<ScenarioConfig[]>([{ ...DEFAULT_SCENARIO }])
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [traces, setTraces] = useState<TraceSummary[]>([])
  const [scenarioStats, setScenarioStats] = useState<StageBScenarioStats[]>([])
  const [executionGraph, setExecutionGraph] = useState<StageBExecutionGraphPayload | null>(null)
  const [executionGraphLoading, setExecutionGraphLoading] = useState(false)
  const [executionGraphError, setExecutionGraphError] = useState<string | null>(null)
  const [selectedScenario, setSelectedScenario] = useState<string | null>(null)
  const [resultView, setResultView] = useState<ResultView>('callback_wcet')
  const [terminalTabs, setTerminalTabs] = useState<TerminalInfo[]>([])
  const [activeTerminalId, setActiveTerminalId] = useState('')
  const [terminalBuffers, setTerminalBuffers] = useState<Record<string, string>>({})
  const [terminalCommand, setTerminalCommand] = useState('')
  const [terminalInput, setTerminalInput] = useState('')
  const [terminalBusy, setTerminalBusy] = useState(false)
  const terminalWsRef = useRef<WebSocket | null>(null)
  const [runProfiles, setRunProfiles] = useState<RunProfile[]>([])
  const [selectedProfileId, setSelectedProfileId] = useState('run_best_sim')
  const [runScriptPath, setRunScriptPath] = useState('/home/jin/ros2_prj/rl_f1tenth/run_best_sim.sh')
  const [runArgs, setRunArgs] = useState('--checkpoint-dir checkpoints/lookahead/highspeed_v1_3lap/best --vgain 0.8 --max-speed 6.8 --offtrack-threshold 1.8 --offtrack-hold-steps 12')
  const [activeRun, setActiveRun] = useState<RunInfo | null>(null)
  const [runBusy, setRunBusy] = useState(false)
  const runPollRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const [preflightHistory, setPreflightHistory] = useState<PreflightHistoryEvent[]>([])
  const [preflightHistoryLoading, setPreflightHistoryLoading] = useState(false)
  const [contexts, setContexts] = useState<ExecutionContext[]>([])
  const [selectedContextId, setSelectedContextId] = useState('')
  const [contextsLoading, setContextsLoading] = useState(false)
  const [bindingContext, setBindingContext] = useState(false)
  const [contextActionError, setContextActionError] = useState<string | null>(null)
  const [preflighting, setPreflighting] = useState(false)
  const [skipPreflightWithinTtl, setSkipPreflightWithinTtl] = useState(true)
  const [preflightTtlSec, setPreflightTtlSec] = useState('60')
  const [preflightRunMode, setPreflightRunMode] = useState<'none' | 'disabled' | 'ran' | 'cached'>('none')
  const [preflightRunCheckedAt, setPreflightRunCheckedAt] = useState<string | null>(null)
  const [preflightRunChecks, setPreflightRunChecks] = useState<Record<string, string>>({})
  const [preflightInProgress, setPreflightInProgress] = useState(false)
  const [creatingContext, setCreatingContext] = useState(false)
  const [deletingContext, setDeletingContext] = useState(false)
  const [newContextName, setNewContextName] = useState('tracing-context')
  const [newContextRosSetup, setNewContextRosSetup] = useState('/opt/ros/humble/setup.bash')
  const [newContextOverlaySetup, setNewContextOverlaySetup] = useState('')
  const [newContextDomainId, setNewContextDomainId] = useState('0')
  const [newContextRmw, setNewContextRmw] = useState('')
  const [newContextExtraSetups, setNewContextExtraSetups] = useState('')
  const [activeTab, setActiveTab] = useState<'setup' | 'trace' | 'overlay'>('setup')
  const cancelledRef = useRef(false)
  const pollIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const applyScenarioStats = useCallback((stats: StageBScenarioStats[]) => {
    setScenarioStats(stats)
    setSelectedScenario((prev) => {
      if (prev && stats.some((s) => s.scenario === prev)) return prev
      return stats[0]?.scenario ?? null
    })
  }, [])

  const loadStageBArtifacts = useCallback(async () => {
    if (!sessionId) return
    const [traceList, stats] = await Promise.all([
      StageBApi.traces(sessionId).catch(() => []),
      StageBApi.callbackStats(sessionId).catch(() => []),
    ])
    setTraces(traceList as TraceSummary[])
    applyScenarioStats(stats as StageBScenarioStats[])
  }, [sessionId, applyScenarioStats])

  const loadExecutionGraph = useCallback(async (scenario?: string) => {
    if (!sessionId) {
      setExecutionGraph(null)
      setExecutionGraphError(null)
      return
    }
    setExecutionGraphLoading(true)
    setExecutionGraphError(null)
    try {
      const payload = await StageBApi.executionGraph(sessionId, scenario)
      setExecutionGraph(payload as StageBExecutionGraphPayload)
    } catch (e) {
      setExecutionGraph(null)
      setExecutionGraphError(e instanceof Error ? e.message : '실행 아키텍처 그래프 로드 실패')
    } finally {
      setExecutionGraphLoading(false)
    }
  }, [sessionId])

  const loadPreflightHistory = useCallback(async () => {
    if (!sessionId) {
      setPreflightHistory([])
      return
    }
    setPreflightHistoryLoading(true)
    try {
      const rows = await StageBApi.preflightHistory(sessionId).catch(() => [])
      setPreflightHistory((rows as PreflightHistoryEvent[]).slice().reverse())
    } finally {
      setPreflightHistoryLoading(false)
    }
  }, [sessionId])

  const loadRunProfiles = useCallback(async () => {
    const rows = await Runs.profiles().catch(() => [])
    setRunProfiles(rows as RunProfile[])
    setSelectedProfileId((prev) => {
      if (prev && (rows as RunProfile[]).some((p) => p.profile_id === prev)) return prev
      return (rows as RunProfile[])[0]?.profile_id ?? ''
    })
  }, [])

  const loadTerminals = useCallback(async () => {
    if (!selectedContextId) {
      setTerminalTabs([])
      setActiveTerminalId('')
      return
    }
    const rows = await Terminals.list().catch(() => [])
    const filtered = (rows as TerminalInfo[]).filter((t) => t.context_id === selectedContextId)
    setTerminalTabs(filtered)
    setActiveTerminalId((prev) => {
      if (prev && filtered.some((t) => t.terminal_id === prev)) return prev
      return filtered[0]?.terminal_id ?? ''
    })
  }, [selectedContextId])

  const createTerminal = useCallback(async () => {
    if (!selectedContextId || terminalBusy) return
    setTerminalBusy(true)
    try {
      const info = await Terminals.create({
        context_id: selectedContextId,
        name: terminalCommand.trim() ? 'cmd-terminal' : 'shell-terminal',
        command: terminalCommand.trim() || undefined,
      })
      setTerminalTabs((prev) => [info as TerminalInfo, ...prev.filter((t) => t.terminal_id !== (info as TerminalInfo).terminal_id)])
      setActiveTerminalId((info as TerminalInfo).terminal_id)
      setTerminalCommand('')
    } catch (e) {
      setContextActionError(e instanceof Error ? e.message : '터미널 생성 실패')
    } finally {
      setTerminalBusy(false)
    }
  }, [selectedContextId, terminalCommand, terminalBusy])

  const closeTerminal = useCallback(async (terminalId: string) => {
    await Terminals.close(terminalId).catch(() => {})
    setTerminalTabs((prev) => prev.filter((t) => t.terminal_id !== terminalId))
    setTerminalBuffers((prev) => {
      const next = { ...prev }
      delete next[terminalId]
      return next
    })
    setActiveTerminalId((prev) => (prev === terminalId ? '' : prev))
  }, [])

  const sendTerminalInput = useCallback(async () => {
    if (!activeTerminalId || !terminalInput) return
    await Terminals.stdin(activeTerminalId, `${terminalInput}\n`).catch(() => {})
    setTerminalInput('')
  }, [activeTerminalId, terminalInput])

  const runProfile = useCallback(async () => {
    if (!selectedContextId || !selectedProfileId || runBusy) return
    setRunBusy(true)
    setContextActionError(null)
    try {
      const run = await Runs.create({
        context_id: selectedContextId,
        session_id: sessionId ?? undefined,
        profile_id: selectedProfileId,
        args: {
          script_path: runScriptPath,
          run_args: runArgs,
        },
      })
      setActiveRun(run as RunInfo)
      await loadTerminals()
      if (runPollRef.current) {
        clearInterval(runPollRef.current)
        runPollRef.current = null
      }
      runPollRef.current = setInterval(async () => {
        const updated = await Runs.get((run as RunInfo).run_id).catch(() => null)
        if (!updated) return
        setActiveRun(updated as RunInfo)
        await loadTerminals()
        const st = (updated as RunInfo).status
        if (st === 'succeeded' || st === 'failed' || st === 'cancelled') {
          if (runPollRef.current) {
            clearInterval(runPollRef.current)
            runPollRef.current = null
          }
          setRunBusy(false)
        }
      }, 1500)
    } catch (e) {
      setRunBusy(false)
      setContextActionError(e instanceof Error ? e.message : 'Run 실행 실패')
    }
  }, [selectedContextId, selectedProfileId, runBusy, runScriptPath, runArgs, loadTerminals])

  const cancelActiveRun = useCallback(async () => {
    if (!activeRun) return
    try {
      await Runs.cancel(activeRun.run_id)
      const updated = await Runs.get(activeRun.run_id).catch(() => null)
      if (updated) {
        setActiveRun(updated as RunInfo)
      } else {
        setActiveRun((prev) => (prev ? { ...prev, status: 'cancelled' } : prev))
      }
      await loadTerminals()
    } catch (e) {
      setContextActionError(e instanceof Error ? e.message : 'Run 중지 실패')
    } finally {
      if (runPollRef.current) {
        clearInterval(runPollRef.current)
        runPollRef.current = null
      }
      setRunBusy(false)
    }
  }, [activeRun, loadTerminals])

  const loadContexts = useCallback(async () => {
    setContextsLoading(true)
    setContextActionError(null)
    try {
      const rows = await Contexts.list()
      setContexts(rows)
      setSelectedContextId((prev) => {
        if (prev && rows.some((ctx) => ctx.context_id === prev)) return prev
        if (activeSession?.context_id && rows.some((ctx) => ctx.context_id === activeSession.context_id)) {
          return activeSession.context_id
        }
        return ''
      })
    } catch (e) {
      setContextActionError(e instanceof Error ? e.message : '컨텍스트 목록 조회 실패')
    } finally {
      setContextsLoading(false)
    }
  }, [activeSession?.context_id])

  const runContextPreflight = useCallback(async () => {
    if (!selectedContextId || preflighting) return
    setPreflighting(true)
    setContextActionError(null)
    try {
      await Contexts.preflight(selectedContextId)
      await loadContexts()
    } catch (e) {
      setContextActionError(e instanceof Error ? e.message : 'Preflight 실패')
    } finally {
      setPreflighting(false)
    }
  }, [selectedContextId, preflighting, loadContexts])

  const createContext = useCallback(async () => {
    if (creatingContext) return
    if (!newContextName.trim()) {
      setContextActionError('컨텍스트 이름을 입력하세요.')
      return
    }
    if (!newContextOverlaySetup.trim()) {
      setContextActionError('overlay setup 경로를 입력하세요.')
      return
    }
    const parsedDomain = Number.parseInt(newContextDomainId, 10)
    if (Number.isNaN(parsedDomain) || parsedDomain < 0) {
      setContextActionError('ROS_DOMAIN_ID는 0 이상의 정수여야 합니다.')
      return
    }

    setCreatingContext(true)
    setContextActionError(null)
    try {
      const created = await Contexts.create({
        name: newContextName.trim(),
        ros_setup: newContextRosSetup.trim() || '/opt/ros/humble/setup.bash',
        overlay_setup: newContextOverlaySetup.trim(),
        extra_setups: newContextExtraSetups
          .split('\n')
          .map((v) => v.trim())
          .filter((v) => v.length > 0),
        ros_domain_id: parsedDomain,
        rmw_implementation: newContextRmw.trim() || null,
      })
      await loadContexts()
      setSelectedContextId(created.context_id)
    } catch (e) {
      setContextActionError(e instanceof Error ? e.message : '컨텍스트 생성 실패')
    } finally {
      setCreatingContext(false)
    }
  }, [
    creatingContext,
    newContextName,
    newContextRosSetup,
    newContextOverlaySetup,
    newContextDomainId,
    newContextExtraSetups,
    newContextRmw,
    loadContexts,
  ])

  const deleteSelectedContext = useCallback(async () => {
    if (!selectedContextId || deletingContext) return
    setDeletingContext(true)
    setContextActionError(null)
    try {
      await Contexts.delete(selectedContextId)
      setSelectedContextId('')
      await refreshActive()
      await loadContexts()
    } catch (e) {
      setContextActionError(e instanceof Error ? e.message : '컨텍스트 삭제 실패')
    } finally {
      setDeletingContext(false)
    }
  }, [selectedContextId, deletingContext, refreshActive, loadContexts])

  const addScenario = () => {
    setScenarios(prev => [
      ...prev,
      { ...DEFAULT_SCENARIO, name: `scenario-${prev.length + 1}` },
    ])
  }

  const updateScenario = (idx: number, s: ScenarioConfig) => {
    setScenarios(prev => prev.map((x, i) => (i === idx ? s : x)))
  }

  const deleteScenario = (idx: number) => {
    setScenarios(prev => prev.filter((_, i) => i !== idx))
  }

  const handleRun = useCallback(async () => {
    if (!sessionId || !selectedContextId) return
    cancelledRef.current = false
    setRunning(true)
    setError(null)
    setPreflightInProgress(Boolean(selectedContextId))
    setPreflightRunMode(selectedContextId ? 'ran' : 'none')
    try {
      const ttl = Number.parseInt(preflightTtlSec, 10)
      const runRes = (await StageBApi.run(
        sessionId,
        scenarios,
        selectedContextId,
        true,
        skipPreflightWithinTtl,
        Number.isFinite(ttl) && ttl >= 0 ? ttl : 60,
      )) as StageBRunResponse
      setPreflightRunMode(runRes.preflight_mode ?? 'none')
      setPreflightRunCheckedAt(runRes.preflight_checked_at ?? null)
      setPreflightRunChecks(runRes.preflight_checks ?? {})
      await new Promise<void>((resolve, reject) => {
        pollIntervalRef.current = setInterval(async () => {
          if (cancelledRef.current) {
            clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null; resolve(); return
          }
          try {
            const status = await StageBApi.status(sessionId)
            if (status.status === 'complete') {
              clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null; resolve()
            } else if (status.status === 'cancelled') {
              clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null; resolve()
            } else if (status.status === 'failed') {
              clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null
              reject(new Error(status.error ?? 'Stage B 실패'))
            }
          } catch (e) { clearInterval(pollIntervalRef.current!); pollIntervalRef.current = null; reject(e) }
        }, 2000)
      })
      if (cancelledRef.current) return
      await loadStageBArtifacts()
      await loadExecutionGraph().catch(() => {})
      await loadPreflightHistory()
      await loadContexts()
      await refreshActive()
    } catch (e) {
      await loadPreflightHistory().catch(() => {})
      await loadContexts().catch(() => {})
      if (selectedContextId) {
        const refreshed = await Contexts.get(selectedContextId).catch(() => null)
        if (refreshed?.last_preflight) {
          setPreflightRunCheckedAt(refreshed.last_preflight.checked_at)
          setPreflightRunChecks(refreshed.last_preflight.checks)
        }
      }
      setError(e instanceof Error ? e.message : '알 수 없는 오류')
    } finally {
      setPreflightInProgress(false)
      setRunning(false)
    }
  }, [
    sessionId,
    scenarios,
    selectedContextId,
    preflightTtlSec,
    skipPreflightWithinTtl,
    refreshActive,
    loadStageBArtifacts,
    loadExecutionGraph,
    loadPreflightHistory,
    loadContexts,
  ])

  const handleCancel = useCallback(async () => {
    if (!sessionId || !running) return
    cancelledRef.current = true
    if (pollIntervalRef.current) { clearInterval(pollIntervalRef.current); pollIntervalRef.current = null }
    setRunning(false)
    setError(null)
    try { await StageBApi.cancel(sessionId) } catch {}
  }, [sessionId, running])

  const stageB = activeSession?.stages['B']
  const selectedRunProfile = runProfiles.find((p) => p.profile_id === selectedProfileId) ?? null
  const selectedContext = selectedContextId
    ? contexts.find((ctx) => ctx.context_id === selectedContextId) ?? null
    : null
  const selectedPreflight: PreflightResult | null = selectedContext?.last_preflight ?? null
  const effectivePreflightChecks: Record<string, string> = Object.keys(preflightRunChecks).length > 0
    ? preflightRunChecks
    : (selectedPreflight?.checks ?? {})
  const effectivePreflightCheckedAt = preflightRunCheckedAt ?? selectedPreflight?.checked_at ?? null
  const preflightModeLabel = (
    preflightRunMode === 'cached'
      ? '캐시 재사용'
      : preflightRunMode === 'ran'
        ? '실행됨'
        : preflightRunMode === 'disabled'
          ? '비활성'
          : '없음'
  )
  const contextReady = Boolean(selectedContextId) && selectedContext?.status === 'ready'
  const traceByScenario = new Map(traces.map((t) => [t.scenario, t]))
  const statsByScenario = new Map(scenarioStats.map((s) => [s.scenario, s]))

  const matchesView = useCallback((preset: string | undefined, view: ResultView) => {
    if (!preset) return false
    if (view === 'callback_wcet') return preset === 'callback_wcet' || preset === 'full'
    if (view === 'executor_queue') return preset === 'executor_queue' || preset === 'full'
    if (view === 'dds_latency') return preset === 'dds_latency' || preset === 'full'
    return false
  }, [])

  const viewStats = scenarioStats.filter((s) => {
    const preset = traceByScenario.get(s.scenario)?.tracepoint_preset ?? s.tracepoint_preset
    return matchesView(preset, resultView)
  })
  const viewScenarios = viewStats.map((s) => s.scenario)
  const selectedStats = viewStats.find((s) => s.scenario === selectedScenario) ?? null
  const effectiveSelectedStats = selectedStats ?? viewStats[0] ?? null
  const effectiveSelectedScenario = effectiveSelectedStats?.scenario ?? null
  const selectedTrace = effectiveSelectedScenario ? traceByScenario.get(effectiveSelectedScenario) ?? null : null
  const visibleCallbacks = (effectiveSelectedStats?.callbacks ?? []).slice(0, 15)
  const selectedPreset = selectedTrace?.tracepoint_preset ?? effectiveSelectedStats?.tracepoint_preset ?? 'unknown'
  const selectedNoCallbackExpected =
    (selectedPreset === 'executor_queue' || selectedPreset === 'dds_latency') &&
    (effectiveSelectedStats?.callback_count ?? 0) === 0
  const analysisLimited = scenarioStats.length > 0 && scenarioStats.every((s) => s.data_source !== 'trace')
  const recentPreflightEvents = preflightHistory.slice(0, 8)
  const canExportSummary = Boolean(sessionId) && viewStats.length > 0

  const exportCallbackSummary = useCallback((format: 'csv' | 'json') => {
    if (!sessionId) return
    const url = StageBApi.callbackStatsExportUrl(sessionId, {
      format,
      view: resultView,
    })
    window.open(url, '_blank', 'noopener,noreferrer')
  }, [sessionId, resultView])

  useEffect(() => {
    if (!sessionId) {
      setContexts([])
      setSelectedContextId('')
      return
    }
    loadContexts().catch(() => {})
  }, [sessionId, loadContexts])

  useEffect(() => {
    loadRunProfiles().catch(() => {})
  }, [loadRunProfiles])

  useEffect(() => {
    loadTerminals().catch(() => {})
  }, [loadTerminals])

  useEffect(() => {
    if (newContextOverlaySetup.trim()) return
    if (selectedContext?.overlay_setup) {
      setNewContextOverlaySetup(selectedContext.overlay_setup)
      return
    }
    if (contexts[0]?.overlay_setup) {
      setNewContextOverlaySetup(contexts[0].overlay_setup)
    }
  }, [selectedContext?.overlay_setup, contexts, newContextOverlaySetup])

  useEffect(() => {
    if (!sessionId) return
    const currentBound = activeSession?.context_id ?? ''
    if (selectedContextId === currentBound) return
    setBindingContext(true)
    setContextActionError(null)
    Sessions.bindContext(sessionId, selectedContextId || null)
      .then(() => refreshActive())
      .catch((e) => setContextActionError(e instanceof Error ? e.message : '컨텍스트 바인딩 실패'))
      .finally(() => setBindingContext(false))
  }, [sessionId, selectedContextId, activeSession?.context_id, refreshActive])

  useEffect(() => {
    if (!sessionId) return
    loadStageBArtifacts().catch(() => {})
  }, [sessionId, loadStageBArtifacts])

  useEffect(() => {
    if (!sessionId) {
      setExecutionGraph(null)
      setExecutionGraphError(null)
      return
    }
    const scenario = selectedScenario || undefined
    loadExecutionGraph(scenario).catch(() => {})
  }, [sessionId, selectedScenario, loadExecutionGraph])

  useEffect(() => {
    if (!sessionId) return
    loadPreflightHistory().catch(() => {})
  }, [sessionId, loadPreflightHistory])

  useEffect(() => {
    if (!activeTerminalId) {
      if (terminalWsRef.current) {
        terminalWsRef.current.close()
        terminalWsRef.current = null
      }
      return
    }
    if (terminalWsRef.current) {
      terminalWsRef.current.close()
      terminalWsRef.current = null
    }
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const ws = new WebSocket(`${protocol}//${window.location.host}/ws/terminals/${activeTerminalId}`)
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as { type?: string; data?: string; exit_code?: number }
        if (msg.type === 'output' || msg.type === 'snapshot') {
          setTerminalBuffers((prev) => {
            const next = `${prev[activeTerminalId] ?? ''}${msg.data ?? ''}`
            const clipped = next.length > 80000 ? next.slice(-80000) : next
            return { ...prev, [activeTerminalId]: clipped }
          })
        }
        if (msg.type === 'exit') {
          setTerminalTabs((prev) =>
            prev.map((t) =>
              t.terminal_id === activeTerminalId ? { ...t, status: 'closed', exit_code: msg.exit_code ?? null } : t,
            ),
          )
        }
      } catch {
        // ignore malformed WS messages
      }
    }
    terminalWsRef.current = ws
    return () => {
      ws.close()
      if (terminalWsRef.current === ws) terminalWsRef.current = null
    }
  }, [activeTerminalId])

  useEffect(() => {
    return () => {
      if (runPollRef.current) {
        clearInterval(runPollRef.current)
        runPollRef.current = null
      }
      if (terminalWsRef.current) {
        terminalWsRef.current.close()
        terminalWsRef.current = null
      }
    }
  }, [])

  useEffect(() => {
    if (viewScenarios.length === 0) {
      setSelectedScenario(null)
      return
    }
    if (!selectedScenario || !viewScenarios.includes(selectedScenario)) {
      setSelectedScenario(viewScenarios[0])
    }
  }, [viewScenarios, selectedScenario])

  return (
    <div className="flex flex-col h-full gap-3">
      {/* Header */}
      <div className="flex items-center justify-between shrink-0">
        <div>
          <h2 className="text-sm font-semibold text-gray-700">Stage B — LTTng 트레이싱</h2>
          <p className="text-xs text-gray-400">시나리오별 콜백 실행 시간 수집</p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          {stageB?.status === 'complete' && (
            <span className="text-xs text-green-600 font-medium">완료</span>
          )}
          <span className="px-2 py-1 rounded border border-gray-200 text-gray-600 bg-gray-50">1 Preflight</span>
          <span className="px-2 py-1 rounded border border-gray-200 text-gray-600 bg-gray-50">2 Context</span>
          <span className="px-2 py-1 rounded border border-gray-200 text-gray-600 bg-gray-50">3 Optional Run</span>
          <span className="px-2 py-1 rounded border border-gray-200 text-gray-600 bg-gray-50">4 Trace</span>
          <span className="px-2 py-1 rounded border border-gray-200 text-gray-600 bg-gray-50">6 Result</span>
        </div>
      </div>

      <div className="shrink-0 flex items-center gap-2">
        <button
          onClick={() => setActiveTab('setup')}
          className={`text-xs px-3 py-1.5 rounded border ${
            activeTab === 'setup'
              ? 'border-blue-500 bg-blue-50 text-blue-700'
              : 'border-gray-300 text-gray-600 hover:bg-gray-50'
          }`}
        >
          환경 준비/타깃 실행
        </button>
        <button
          onClick={() => setActiveTab('trace')}
          className={`text-xs px-3 py-1.5 rounded border ${
            activeTab === 'trace'
              ? 'border-blue-500 bg-blue-50 text-blue-700'
              : 'border-gray-300 text-gray-600 hover:bg-gray-50'
          }`}
        >
          트레이싱 실행/결과
        </button>
        <button
          onClick={() => setActiveTab('overlay')}
          className={`text-xs px-3 py-1.5 rounded border ${
            activeTab === 'overlay'
              ? 'border-blue-500 bg-blue-50 text-blue-700'
              : 'border-gray-300 text-gray-600 hover:bg-gray-50'
          }`}
        >
          실행 아키텍처 오버레이
        </button>
      </div>

      {activeTab === 'setup' && (
      <>
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-3 shrink-0 -mt-1">
      <div className="border border-gray-200 rounded-lg px-3 py-2 bg-white">
        <div className="text-xs font-semibold text-blue-700 mb-1">1) Preflight 설정</div>
        <div className="flex items-center gap-3 flex-wrap text-[11px]">
          <span className="text-gray-600">Stage B 시작 전 preflight 자동검사</span>
          <label className="inline-flex items-center gap-1 text-gray-700">
            <input
              type="checkbox"
              checked={skipPreflightWithinTtl}
              onChange={(e) => setSkipPreflightWithinTtl(e.target.checked)}
              className="h-3 w-3"
            />
            TTL 내 재검사 스킵
          </label>
          <label className="inline-flex items-center gap-1 text-gray-700">
            TTL
            <input
              type="number"
              min={0}
              className="w-16 border border-gray-300 rounded px-1 py-0.5 text-[11px]"
              value={preflightTtlSec}
              onChange={(e) => setPreflightTtlSec(e.target.value)}
            />
            sec
          </label>
          <span className="text-gray-500">최근 실행: {preflightModeLabel}</span>
          {preflightInProgress && (
            <span className="inline-flex items-center gap-1 text-blue-700">
              <span className="inline-block w-2.5 h-2.5 border border-blue-300 border-t-blue-700 rounded-full animate-spin" />
              preflight 검사 중...
            </span>
          )}
        </div>
        {effectivePreflightCheckedAt && (
          <div className="mt-1 text-[11px] text-gray-500">
            최근 검사 시각: {new Date(effectivePreflightCheckedAt).toLocaleString()}
          </div>
        )}
        {Object.keys(effectivePreflightChecks).length > 0 && (
          <div className="mt-1 flex items-center gap-1.5 flex-wrap text-[11px]">
            {Object.entries(effectivePreflightChecks).map(([check, status]) => (
              <span
                key={`${check}-${status}`}
                className={`px-1.5 py-0.5 rounded border ${
                  status === 'ok'
                    ? 'bg-green-50 text-green-700 border-green-200'
                    : status === 'warn'
                      ? 'bg-amber-50 text-amber-700 border-amber-200'
                      : 'bg-red-50 text-red-700 border-red-200'
                }`}
              >
                {check}: {status}
              </span>
            ))}
          </div>
        )}
        <details className="mt-2 border-t border-gray-100 pt-2">
          <summary className="cursor-pointer text-[11px] font-medium text-gray-700 select-none">
            Preflight 타임라인 (최근)
          </summary>
          <div className="mt-2">
            <div className="flex items-center justify-end">
              <button
                onClick={() => loadPreflightHistory().catch(() => {})}
                className="text-[11px] border border-gray-300 px-2 py-0.5 rounded hover:bg-gray-50"
                disabled={preflightHistoryLoading}
              >
                {preflightHistoryLoading ? '갱신 중...' : '갱신'}
              </button>
            </div>
            <div className="mt-1 max-h-28 overflow-auto border border-gray-100 rounded">
              {recentPreflightEvents.length === 0 ? (
                <div className="px-2 py-2 text-[11px] text-gray-400">기록 없음</div>
              ) : (
                <table className="min-w-full text-[11px]">
                  <thead className="bg-gray-50 sticky top-0">
                    <tr className="text-gray-500">
                      <th className="text-left px-2 py-1 font-medium">시각</th>
                      <th className="text-left px-2 py-1 font-medium">Mode</th>
                      <th className="text-left px-2 py-1 font-medium">결과</th>
                      <th className="text-left px-2 py-1 font-medium">Context</th>
                      <th className="text-left px-2 py-1 font-medium">Fail</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recentPreflightEvents.map((ev) => (
                      <tr key={ev.event_id} className="border-t border-gray-100">
                        <td className="px-2 py-1 text-gray-500">{new Date(ev.recorded_at).toLocaleTimeString()}</td>
                        <td className="px-2 py-1 font-mono">{ev.preflight_mode}</td>
                        <td className="px-2 py-1">
                          <span
                            className={`px-1 py-0.5 rounded border ${
                              ev.result_status === 'ready'
                                ? 'bg-green-50 text-green-700 border-green-200'
                                : ev.result_status === 'skipped'
                                  ? 'bg-gray-50 text-gray-600 border-gray-200'
                                  : 'bg-red-50 text-red-700 border-red-200'
                            }`}
                          >
                            {ev.result_status}
                          </span>
                        </td>
                        <td className="px-2 py-1 max-w-[12rem] truncate" title={ev.context_name ?? ev.context_id ?? '-'}>
                          {ev.context_name ?? ev.context_id ?? '-'}
                        </td>
                        <td className="px-2 py-1 max-w-[14rem] truncate" title={(ev.failed_checks ?? []).join(', ') || '-'}>
                          {(ev.failed_checks ?? []).join(', ') || '-'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </details>
      </div>
      <div className="shrink-0 border border-gray-200 rounded-lg bg-white p-3">
        <div className="text-xs font-semibold text-blue-700 mb-2">2) 실행 컨텍스트 준비</div>
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-xs font-medium text-gray-700">실행 컨텍스트</span>
          <select
            className="text-xs border border-gray-300 rounded px-2 py-1 min-w-64"
            value={selectedContextId}
            onChange={(e) => setSelectedContextId(e.target.value)}
            disabled={bindingContext}
          >
            <option value="">컨텍스트 선택...</option>
            {contexts.map((ctx) => (
              <option key={ctx.context_id} value={ctx.context_id}>
                {ctx.name} · domain {ctx.ros_domain_id} · {ctx.status}
              </option>
            ))}
          </select>
          <button
            onClick={() => loadContexts().catch(() => {})}
            className="text-xs border border-gray-300 px-2.5 py-1 rounded hover:bg-gray-50"
            disabled={contextsLoading}
          >
            {contextsLoading ? '새로고침 중...' : '새로고침'}
          </button>
          <button
            onClick={() => runContextPreflight().catch(() => {})}
            className="text-xs border border-blue-300 text-blue-700 px-2.5 py-1 rounded hover:bg-blue-50 disabled:opacity-50"
            disabled={!selectedContextId || preflighting}
          >
            {preflighting ? 'Preflight 검사 중...' : 'Preflight 검사'}
          </button>
          <button
            onClick={() => deleteSelectedContext().catch(() => {})}
            className="text-xs border border-red-300 text-red-700 px-2.5 py-1 rounded hover:bg-red-50 disabled:opacity-50"
            disabled={!selectedContextId || deletingContext}
          >
            {deletingContext ? '삭제 중...' : '선택 컨텍스트 삭제'}
          </button>
          {selectedContext && (
            <span className="text-[11px] text-gray-500">
              ROS_DOMAIN_ID {selectedContext.ros_domain_id}
              {selectedContext.rmw_implementation ? ` · ${selectedContext.rmw_implementation}` : ''}
            </span>
          )}
          {bindingContext && (
            <span className="text-[11px] text-blue-600">세션에 컨텍스트 저장 중...</span>
          )}
        </div>
        {selectedContext && (
          <div className="mt-2 text-[11px] text-gray-500">
            <div className="truncate" title={selectedContext.overlay_setup}>
              overlay: <span className="font-mono">{selectedContext.overlay_setup}</span>
            </div>
            {selectedPreflight && (
              <div className="mt-1 flex items-center gap-2 flex-wrap">
                <span
                  className={`px-1.5 py-0.5 rounded border ${
                    selectedPreflight.status === 'ready'
                      ? 'bg-green-50 text-green-700 border-green-200'
                      : 'bg-red-50 text-red-700 border-red-200'
                  }`}
                >
                  preflight: {selectedPreflight.status}
                </span>
                {selectedPreflight.messages.slice(0, 2).map((msg, idx) => (
                  <span key={`${msg}-${idx}`} className="truncate max-w-[24rem]" title={msg}>{msg}</span>
                ))}
              </div>
            )}
            {selectedPreflight && Object.keys(selectedPreflight.checks).length > 0 && (
              <div className="mt-1 flex items-center gap-1.5 flex-wrap">
                {Object.entries(selectedPreflight.checks).map(([check, status]) => (
                  <span
                    key={check}
                    className={`px-1.5 py-0.5 rounded border ${
                      status === 'ok'
                        ? 'bg-green-50 text-green-700 border-green-200'
                        : status === 'warn'
                          ? 'bg-amber-50 text-amber-700 border-amber-200'
                          : 'bg-red-50 text-red-700 border-red-200'
                    }`}
                  >
                    {check}: {status}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
        <details className="mt-3 border-t border-gray-200 pt-3">
          <summary className="cursor-pointer text-xs font-medium text-gray-700 select-none">
            새 컨텍스트 생성/수정
          </summary>
          <div className="mt-2 grid grid-cols-2 gap-2">
            <input
              className="text-xs border border-gray-300 rounded px-2 py-1"
              placeholder="name"
              value={newContextName}
              onChange={(e) => setNewContextName(e.target.value)}
            />
            <input
              className="text-xs border border-gray-300 rounded px-2 py-1"
              placeholder="ROS_DOMAIN_ID"
              value={newContextDomainId}
              onChange={(e) => setNewContextDomainId(e.target.value)}
            />
            <input
              className="text-xs border border-gray-300 rounded px-2 py-1 col-span-2 font-mono"
              placeholder="/opt/ros/humble/setup.bash"
              value={newContextRosSetup}
              onChange={(e) => setNewContextRosSetup(e.target.value)}
            />
            <input
              className="text-xs border border-gray-300 rounded px-2 py-1 col-span-2 font-mono"
              placeholder="<tracing_overlay>/install/setup.bash"
              value={newContextOverlaySetup}
              onChange={(e) => setNewContextOverlaySetup(e.target.value)}
            />
            <input
              className="text-xs border border-gray-300 rounded px-2 py-1 col-span-2 font-mono"
              placeholder="RMW_IMPLEMENTATION (optional)"
              value={newContextRmw}
              onChange={(e) => setNewContextRmw(e.target.value)}
            />
            <textarea
              className="text-xs border border-gray-300 rounded px-2 py-1 col-span-2 font-mono h-16 resize-y"
              placeholder="extra setup scripts (one path per line)"
              value={newContextExtraSetups}
              onChange={(e) => setNewContextExtraSetups(e.target.value)}
            />
          </div>
          <div className="mt-2">
            <button
              onClick={() => createContext().catch(() => {})}
              className="text-xs border border-green-300 text-green-700 px-2.5 py-1 rounded hover:bg-green-50 disabled:opacity-50"
              disabled={creatingContext}
            >
              {creatingContext ? '생성 중...' : '컨텍스트 생성'}
            </button>
          </div>
        </details>
        {contextActionError && (
          <div className="mt-2 text-xs text-red-700 bg-red-50 border border-red-200 rounded px-2 py-1.5">
            {contextActionError}
          </div>
        )}
        {!selectedContextId && (
          <div className="mt-2 text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded px-2 py-1.5">
            Stage B 실행에는 active context가 필수입니다.
          </div>
        )}
        {selectedContextId && !contextReady && (
          <div className="mt-2 text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded px-2 py-1.5">
            선택한 컨텍스트 상태가 `{selectedContext?.status ?? 'unknown'}` 입니다. Preflight 검사 후 `ready` 상태에서 실행하세요.
          </div>
        )}
      </div>
      </div>

      {error && (
        <div className="text-xs text-red-600 bg-red-50 border border-red-200 rounded px-3 py-2 shrink-0">
          {error}
        </div>
      )}

      <details className="shrink-0 border border-gray-200 rounded-lg bg-white p-3">
        <summary className="cursor-pointer text-xs font-semibold text-blue-700 select-none">
          3) 타깃 실행 도구 (선택) — Run Profile / Embedded Terminal
        </summary>
        <div className="grid grid-cols-2 gap-3 mt-2">
          <div className="space-y-2">
            <label className="block">
              <span className="text-[11px] text-gray-500">Run Profile</span>
              <select
                className="mt-1 w-full border border-gray-300 rounded px-2 py-1 text-xs"
                value={selectedProfileId}
                onChange={(e) => setSelectedProfileId(e.target.value)}
              >
                {runProfiles.map((p) => (
                  <option key={p.profile_id} value={p.profile_id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="text-[11px] text-gray-500">script_path</span>
              <input
                className="mt-1 w-full border border-gray-300 rounded px-2 py-1 text-xs font-mono"
                value={runScriptPath}
                onChange={(e) => setRunScriptPath(e.target.value)}
              />
            </label>
            <label className="block">
              <span className="text-[11px] text-gray-500">run_args</span>
              <input
                className="mt-1 w-full border border-gray-300 rounded px-2 py-1 text-xs font-mono"
                value={runArgs}
                onChange={(e) => setRunArgs(e.target.value)}
              />
            </label>
            <div className="flex items-center gap-2">
              <button
                onClick={() => runProfile().catch(() => {})}
                disabled={!contextReady || runBusy || !selectedProfileId}
                className="text-xs border border-blue-300 text-blue-700 px-2.5 py-1 rounded hover:bg-blue-50 disabled:opacity-50"
              >
                {runBusy ? '실행 중...' : 'Profile 실행'}
              </button>
              {activeRun && (activeRun.status === 'queued' || activeRun.status === 'running') && (
                <button
                  onClick={() => cancelActiveRun().catch(() => {})}
                  className="text-xs border border-red-300 text-red-700 px-2.5 py-1 rounded hover:bg-red-50"
                >
                  실행 중지
                </button>
              )}
              {activeRun && (
                <span className="text-[11px] text-gray-500">
                  상태 {activeRun.status}
                </span>
              )}
            </div>
            {selectedRunProfile && (
              <div className="text-[11px] text-gray-500 border border-gray-100 rounded px-2 py-1.5 bg-gray-50">
                {selectedRunProfile.commands.map((cmd) => (
                  <div key={cmd.command_id} className="font-mono truncate" title={cmd.cmd}>
                    {cmd.command_id}: {cmd.restart_policy}
                    {cmd.depends_on.length > 0 ? ` (depends_on: ${cmd.depends_on.join(', ')})` : ''}
                  </div>
                ))}
              </div>
            )}
            {activeRun?.status === 'failed' && (
              <div className="text-xs text-red-700 bg-red-50 border border-red-200 rounded px-2 py-1.5">
                <div>실패 단계: {activeRun.failed_stage ?? '-'}</div>
                <div className="truncate" title={activeRun.failed_command ?? ''}>명령: {activeRun.failed_command ?? '-'}</div>
                <div className="mt-1">stderr(10줄):</div>
                <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap">{activeRun.stderr_preview.join('\n') || '-'}</pre>
              </div>
            )}
            <div className="border-t border-gray-100 pt-2">
              <div className="text-[11px] text-gray-500 mb-1">수동 터미널 생성</div>
              <div className="flex items-center gap-2">
                <input
                  className="flex-1 border border-gray-300 rounded px-2 py-1 text-xs font-mono"
                  placeholder="optional command (empty => interactive shell)"
                  value={terminalCommand}
                  onChange={(e) => setTerminalCommand(e.target.value)}
                />
                <button
                  onClick={() => createTerminal().catch(() => {})}
                  disabled={!contextReady || terminalBusy}
                  className="text-xs border border-gray-300 px-2.5 py-1 rounded hover:bg-gray-50 disabled:opacity-50"
                >
                  생성
                </button>
              </div>
            </div>
          </div>

          <div className="border border-gray-200 rounded p-2">
            <div className="flex items-center gap-1 flex-wrap">
              {terminalTabs.length === 0 && (
                <span className="text-[11px] text-gray-400">터미널 없음</span>
              )}
              {terminalTabs.map((t) => (
                <button
                  key={t.terminal_id}
                  onClick={() => setActiveTerminalId(t.terminal_id)}
                  className={`text-[11px] px-2 py-0.5 rounded border ${
                    activeTerminalId === t.terminal_id
                      ? 'border-blue-500 bg-blue-50 text-blue-700'
                      : 'border-gray-300 text-gray-600 hover:bg-gray-50'
                  }`}
                >
                  {t.name}
                </button>
              ))}
              {activeTerminalId && (
                <button
                  onClick={() => closeTerminal(activeTerminalId).catch(() => {})}
                  className="text-[11px] px-2 py-0.5 rounded border border-red-300 text-red-700 hover:bg-red-50"
                >
                  닫기
                </button>
              )}
            </div>
            <pre className="mt-2 h-40 overflow-auto rounded bg-gray-900 text-gray-100 p-2 text-[11px] font-mono whitespace-pre-wrap">
              {activeTerminalId ? terminalBuffers[activeTerminalId] ?? '' : ''}
            </pre>
            <div className="mt-2 flex items-center gap-2">
              <input
                className="flex-1 border border-gray-300 rounded px-2 py-1 text-xs font-mono"
                placeholder="stdin 입력 후 Enter"
                value={terminalInput}
                onChange={(e) => setTerminalInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    sendTerminalInput().catch(() => {})
                  }
                }}
              />
              <button
                onClick={() => sendTerminalInput().catch(() => {})}
                disabled={!activeTerminalId}
                className="text-xs border border-gray-300 px-2.5 py-1 rounded hover:bg-gray-50 disabled:opacity-50"
              >
                전송
              </button>
            </div>
          </div>
        </div>
      </details>
      </>
      )}

      {activeTab === 'trace' && (
      <div className="flex-1 min-h-0 grid grid-rows-[minmax(280px,44%)_minmax(0,1fr)] gap-3">
        {/* 1~4: 입력/실행 */}
        <div className="min-h-0 border border-gray-200 rounded-lg bg-white p-3 flex flex-col gap-3">
          <div className="shrink-0">
            <div className="text-xs font-semibold text-blue-700">4) 트레이싱 입력/실행</div>
            <div className="text-[11px] text-gray-500 mt-0.5">
              시나리오를 편집한 뒤 상단의 <span className="font-medium">트레이싱 시작</span>을 실행하세요.
            </div>
            <div className="mt-2 flex items-center gap-2 flex-wrap">
              <button
                onClick={addScenario}
                disabled={running}
                className="text-xs border border-gray-300 px-3 py-1 rounded hover:bg-gray-50 disabled:opacity-50"
              >
                + 시나리오
              </button>
              <button
                onClick={handleRun}
                disabled={running || !sessionId || scenarios.length === 0 || !contextReady || bindingContext}
                className="text-sm px-4 py-1.5 bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50 flex items-center gap-2"
              >
                {running ? (
                  <>
                    <span className="inline-block w-3 h-3 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                    트레이싱 중...
                  </>
                ) : '트레이싱 시작'}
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
          <div className="flex-1 space-y-3 overflow-auto">
            {scenarios.map((s, i) => (
              <ScenarioItem
                key={i}
                scenario={s}
                idx={i}
                onChange={updateScenario}
                onDelete={deleteScenario}
              />
            ))}
          </div>
          <div className="shrink-0 text-[11px] text-gray-500 bg-gray-50 border border-gray-200 rounded px-3 py-2">
            Stage B Runtime(rqt_graph)은 가운데 컬럼 하단 패널에서 확인하세요.
          </div>
        </div>

        {/* 6: 결과 */}
        <div className="min-h-0 border border-gray-200 rounded-lg bg-white p-3 space-y-3 overflow-auto">
          <div className="shrink-0">
            <div className="text-xs font-semibold text-blue-700">6) 결과 창</div>
            <div className="text-[11px] text-gray-500 mt-0.5">
              트레이싱 완료 후 시나리오별 결과가 아래에 표시됩니다.
            </div>
          </div>
          {traces.length === 0 && (
            <div className="text-xs text-gray-500 bg-gray-50 border border-gray-200 rounded px-3 py-2">
              아직 수집된 트레이스가 없습니다. 입력 창에서 시나리오를 설정하고 트레이싱을 실행하세요.
            </div>
          )}
          <div>
                <div className="text-xs font-medium text-gray-600 mb-2">수집된 트레이스</div>
                <div className="space-y-1 max-h-28 overflow-auto">
                  {traces.length === 0 ? (
                    <div className="text-xs text-gray-400 border border-dashed border-gray-200 rounded px-2 py-2">
                      수집 결과 대기 중
                    </div>
                  ) : (
                    traces.map(t => (
                      <div key={t.scenario} className="text-xs bg-gray-50 border border-gray-200 rounded px-2 py-1.5">
                        <div className="font-mono text-gray-700 truncate" title={t.trace_path}>{t.scenario}</div>
                        <div className="text-gray-400 mt-0.5">
                          {t.size_mb.toFixed(1)} MB
                          <span className="mx-1">·</span>
                          {presetLabel(t.tracepoint_preset)}
                        </div>
                        <div className="text-gray-500 mt-0.5">
                          노드 {(t.observed_node_count ?? t.observed_nodes?.length ?? 0).toLocaleString()}개
                        </div>
                        {!!t.observed_nodes?.length && (
                          <div
                            className="mt-0.5 font-mono text-[11px] text-gray-500 truncate"
                            title={t.observed_nodes.join('\n')}
                          >
                            {t.observed_nodes.slice(0, 3).join(', ')}
                            {t.observed_nodes.length > 3 ? ` 외 ${t.observed_nodes.length - 3}` : ''}
                          </div>
                        )}
                      </div>
                    ))
                  )}
                </div>
              </div>

            {traces.length > 0 && (
              <div className="border border-gray-200 rounded-lg">
                <div className="px-3 py-2 border-b border-gray-200 text-xs font-medium text-gray-700">
                  프리셋별 결과 확인 (3개)
                </div>
                <div className="grid grid-cols-2 gap-2 p-2">
                  {PRESETS.map((preset) => {
                    const traceScenarios = traces.filter((t) => matchesView(t.tracepoint_preset, preset.key))
                    const statsForPreset = scenarioStats.filter((s) => {
                      const key = traceByScenario.get(s.scenario)?.tracepoint_preset ?? s.tracepoint_preset
                      return matchesView(key, preset.key)
                    })
                    const callbackSamples = statsForPreset.reduce((acc, s) => acc + s.sample_count, 0)
                    const hasCallbackData = callbackSamples > 0
                    const callbackFocused = preset.key === 'callback_wcet'
                    return (
                      <div key={preset.key} className="border border-gray-200 rounded px-2 py-2 bg-white">
                        <div className="flex items-center justify-between">
                          <div className="text-xs font-medium text-gray-700">{preset.label}</div>
                          <span
                            className={`text-[10px] px-1.5 py-0.5 rounded border ${
                              traceScenarios.length === 0
                                ? 'bg-gray-100 text-gray-500 border-gray-200'
                                : callbackFocused && hasCallbackData
                                  ? 'bg-green-100 text-green-700 border-green-200'
                                  : callbackFocused
                                    ? 'bg-amber-100 text-amber-700 border-amber-200'
                                    : 'bg-blue-100 text-blue-700 border-blue-200'
                            }`}
                          >
                            {traceScenarios.length === 0
                              ? '미실행'
                              : callbackFocused
                                ? hasCallbackData
                                  ? '데이터 있음'
                                  : '콜백 요약 없음'
                                : '트레이스 수집됨'}
                          </span>
                        </div>
                        <div className="mt-1 text-[11px] text-gray-500">
                          시나리오 {traceScenarios.length}개
                          <span className="mx-1">·</span>
                          {callbackFocused
                            ? `콜백 샘플 ${callbackSamples.toLocaleString()}개`
                            : `콜백 샘플 ${callbackSamples.toLocaleString()}개 (참고)`}
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
            )}

            {traces.length > 0 && (
              <div className="border border-gray-200 rounded-lg">
                <div className="px-3 py-2 border-b border-gray-200">
                  <div className="text-xs font-medium text-gray-700">결과 보기</div>
                  <div className="mt-2 flex flex-wrap gap-1">
                    {PRESETS.map((p) => (
                      <button
                        key={p.key}
                        onClick={() => setResultView(p.key)}
                        className={`text-xs px-2 py-1 rounded border ${
                          resultView === p.key
                            ? 'border-blue-500 bg-blue-50 text-blue-700'
                            : 'border-gray-300 text-gray-600 hover:bg-gray-50'
                        }`}
                      >
                        {p.label}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="px-3 py-2 text-xs text-gray-500">
                  현재 보기에서 매칭된 시나리오: {viewScenarios.length}개
                </div>
              </div>
            )}

            {resultView === 'callback_wcet' && viewStats.length > 0 && (
              <div className="border border-gray-200 rounded-lg">
                <div className="px-3 py-2 border-b border-gray-200">
                  <div className="flex items-center justify-between gap-2">
                    <div className="text-xs font-medium text-gray-700">시나리오별 콜백 실행시간 요약</div>
                    <div className="flex items-center gap-1">
                      <button
                        onClick={() => exportCallbackSummary('csv')}
                        disabled={!canExportSummary}
                        className="text-[11px] px-2 py-1 rounded border border-gray-300 text-gray-600 hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed"
                      >
                        CSV Export
                      </button>
                      <button
                        onClick={() => exportCallbackSummary('json')}
                        disabled={!canExportSummary}
                        className="text-[11px] px-2 py-1 rounded border border-gray-300 text-gray-600 hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed"
                      >
                        JSON Export
                      </button>
                    </div>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-1">
                    {viewStats.map((s) => {
                      return (
                      <button
                        key={s.scenario}
                        onClick={() => setSelectedScenario(s.scenario)}
                        className={`text-xs px-2 py-1 rounded border ${
                          effectiveSelectedScenario === s.scenario
                            ? 'border-blue-500 bg-blue-50 text-blue-700'
                            : 'border-gray-300 text-gray-600 hover:bg-gray-50'
                        }`}
                      >
                        {s.scenario}
                        <span className="ml-1 opacity-70">
                          ({presetLabel(traceByScenario.get(s.scenario)?.tracepoint_preset ?? s.tracepoint_preset)})
                        </span>
                      </button>
                      )
                    })}
                  </div>
                  {effectiveSelectedStats && (
                    <div className="mt-2 text-xs text-gray-500 flex items-center gap-2">
                      <span>
                        프리셋 {presetLabel(selectedPreset)} · 콜백 {effectiveSelectedStats.callback_count}개 · 샘플 {effectiveSelectedStats.sample_count.toLocaleString()}개
                      </span>
                      {effectiveSelectedStats.data_source === 'synthetic' && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-700 border border-amber-200">
                          synthetic
                        </span>
                      )}
                    </div>
                  )}
                  {selectedNoCallbackExpected && (
                    <div className="mt-2 text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded px-2 py-1.5">
                      선택한 프리셋은 콜백 start/end를 포함하지 않아 콜백 실행시간 요약이 비어있을 수 있습니다.
                      콜백 시간 확인은 `Callback WCET` 또는 `Full` 프리셋을 사용하세요.
                    </div>
                  )}
                </div>

                <div className="max-h-[22rem] overflow-auto">
                  <table className="min-w-full text-xs">
                    <thead className="bg-gray-50">
                      <tr className="text-gray-500">
                        <th className="text-left px-3 py-2 font-medium">Callback</th>
                        <th className="text-left px-3 py-2 font-medium">Node</th>
                        <th className="text-right px-3 py-2 font-medium">n</th>
                        <th className="text-right px-3 py-2 font-medium">mean</th>
                        <th className="text-right px-3 py-2 font-medium">p95</th>
                        <th className="text-right px-3 py-2 font-medium">p99</th>
                        <th className="text-right px-3 py-2 font-medium">max</th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleCallbacks.map((row, idx) => (
                        <tr key={`${row.callback_name}-${row.node_name ?? 'unknown'}-${idx}`} className="border-t border-gray-100">
                          <td className="px-3 py-1.5 font-mono text-gray-700 max-w-[14rem] truncate" title={row.callback_name}>
                            {row.callback_name}
                          </td>
                          <td className="px-3 py-1.5 font-mono text-gray-500 max-w-[12rem] truncate" title={row.node_name ?? 'unknown'}>
                            {row.node_name ?? 'unknown'}
                          </td>
                          <td className="px-3 py-1.5 text-right text-gray-500">{row.sample_count.toLocaleString()}</td>
                          <td className="px-3 py-1.5 text-right">{row.mean_us.toFixed(1)}</td>
                          <td className="px-3 py-1.5 text-right">{row.p95_us.toFixed(1)}</td>
                          <td className="px-3 py-1.5 text-right font-medium text-blue-700">{row.p99_us.toFixed(1)}</td>
                          <td className="px-3 py-1.5 text-right font-medium text-orange-700">{row.max_us.toFixed(1)}</td>
                        </tr>
                      ))}
                      {visibleCallbacks.length === 0 && (
                        <tr>
                          <td colSpan={7} className="px-3 py-6 text-center text-gray-400">
                            콜백 실행시간 데이터가 없습니다.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

          {(resultView === 'executor_queue' || resultView === 'dds_latency') && traces.length > 0 && (
              <div className="border border-gray-200 rounded-lg">
                <div className="px-3 py-2 border-b border-gray-200">
                  <div className="text-xs font-medium text-gray-700">
                    {resultView === 'executor_queue' ? 'Executor Queue 결과' : 'DDS Latency 결과'}
                  </div>
                  {analysisLimited && (
                    <div className="mt-2 text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded px-2 py-1.5">
                      현재 환경은 synthetic 모드라 상세 {resultView === 'executor_queue' ? 'executor' : 'DDS'} 지표 자동 계산이 제한됩니다.
                    </div>
                  )}
                </div>
                <div className="max-h-[18rem] overflow-auto">
                  <table className="min-w-full text-xs">
                    <thead className="bg-gray-50 sticky top-0">
                      {resultView === 'executor_queue' ? (
                        <tr className="text-gray-500">
                          <th className="text-left px-3 py-2 font-medium">Scenario</th>
                          <th className="text-left px-3 py-2 font-medium">Preset</th>
                          <th className="text-right px-3 py-2 font-medium">Trace MB</th>
                          <th className="text-right px-3 py-2 font-medium">Events</th>
                          <th className="text-right px-3 py-2 font-medium">Execute/Ready</th>
                          <th className="text-right px-3 py-2 font-medium">Wait(-1%)</th>
                          <th className="text-left px-3 py-2 font-medium">Top Proc</th>
                        </tr>
                      ) : (
                        <tr className="text-gray-500">
                          <th className="text-left px-3 py-2 font-medium">Scenario</th>
                          <th className="text-left px-3 py-2 font-medium">Preset</th>
                          <th className="text-right px-3 py-2 font-medium">Trace MB</th>
                          <th className="text-right px-3 py-2 font-medium">RMW Pub</th>
                          <th className="text-right px-3 py-2 font-medium">RMW Take(성공률)</th>
                          <th className="text-right px-3 py-2 font-medium">Pub p95(ms)</th>
                          <th className="text-right px-3 py-2 font-medium">Take p95(ms)</th>
                          <th className="text-left px-3 py-2 font-medium">Top Pub/Take</th>
                        </tr>
                      )}
                    </thead>
                    <tbody>
                      {viewScenarios.map((name) => {
                        const t = traceByScenario.get(name)
                        if (!t) return null
                        const s = statsByScenario.get(name)
                        const execMetrics = s?.executor_metrics
                        const ddsMetrics = s?.dds_metrics
                        const execReadyCount = execMetrics?.get_next_ready_count ?? 0
                        const execExecCount = execMetrics?.execute_count ?? 0
                        const execRatio = execMetrics?.execute_per_ready_pct ?? 0
                        const waitCount = execMetrics?.wait_for_work_count ?? 0
                        const waitNegPct = execMetrics?.wait_timeout_negative_pct ?? 0
                        const ddsTakeCount = ddsMetrics?.rmw_take_count ?? 0
                        const ddsTakeSuccessPct = ddsMetrics?.rmw_take_success_pct ?? 0
                        const topExecProc = execMetrics?.top_procname ?? '-'
                        const topExecCount = execMetrics?.top_procname_events ?? 0
                        const topPubProc = ddsMetrics?.top_publisher_procname ?? '-'
                        const topTakeProc = ddsMetrics?.top_taker_procname ?? '-'
                        return (
                          <tr key={name} className="border-t border-gray-100">
                            <td className="px-3 py-1.5 font-mono text-gray-700">{name}</td>
                            <td className="px-3 py-1.5 text-gray-500">{presetLabel(t.tracepoint_preset)}</td>
                            <td className="px-3 py-1.5 text-right">{t.size_mb.toFixed(1)}</td>
                            {resultView === 'executor_queue' ? (
                              <>
                                <td className="px-3 py-1.5 text-right">{(execMetrics?.event_count ?? 0).toLocaleString()}</td>
                                <td className="px-3 py-1.5 text-right">
                                  {execExecCount.toLocaleString()}/{execReadyCount.toLocaleString()} ({execRatio.toFixed(1)}%)
                                </td>
                                <td className="px-3 py-1.5 text-right">
                                  {waitCount.toLocaleString()} ({waitNegPct.toFixed(1)}%)
                                </td>
                                <td
                                  className="px-3 py-1.5 text-gray-600 max-w-[12rem] truncate"
                                  title={execMetrics?.available === false ? (execMetrics.error ?? '') : topExecProc}
                                >
                                  {execMetrics?.available === false
                                    ? 'metrics unavailable'
                                    : `${topExecProc} (${topExecCount.toLocaleString()})`}
                                </td>
                              </>
                            ) : (
                              <>
                                <td className="px-3 py-1.5 text-right">{(ddsMetrics?.rmw_publish_count ?? 0).toLocaleString()}</td>
                                <td className="px-3 py-1.5 text-right">
                                  {ddsTakeCount.toLocaleString()} ({ddsTakeSuccessPct.toFixed(1)}%)
                                </td>
                                <td className="px-3 py-1.5 text-right">
                                  {ddsMetrics?.publish_interval_p95_ms == null ? '-' : ddsMetrics.publish_interval_p95_ms.toFixed(3)}
                                </td>
                                <td className="px-3 py-1.5 text-right">
                                  {ddsMetrics?.take_success_interval_p95_ms == null ? '-' : ddsMetrics.take_success_interval_p95_ms.toFixed(3)}
                                </td>
                                <td
                                  className="px-3 py-1.5 text-gray-600 max-w-[14rem] truncate"
                                  title={ddsMetrics?.available === false ? (ddsMetrics.error ?? '') : `${topPubProc} / ${topTakeProc}`}
                                >
                                  {ddsMetrics?.available === false ? 'metrics unavailable' : `${topPubProc} / ${topTakeProc}`}
                                </td>
                              </>
                            )}
                          </tr>
                        )
                      })}
                      {viewScenarios.length === 0 && (
                        <tr>
                          <td colSpan={resultView === 'executor_queue' ? 7 : 8} className="px-3 py-6 text-center text-gray-400">
                            해당 프리셋으로 실행된 시나리오가 없습니다.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
          )}

        </div>
      </div>
      )}

      {activeTab === 'overlay' && (
        <div className="flex-1 min-h-0 flex flex-col gap-3">
          <div className="shrink-0 border border-gray-200 rounded-lg bg-white px-3 py-2">
            <div className="text-xs font-semibold text-blue-700">실행 아키텍처 + Stage B 오버레이</div>
            <div className="mt-1 text-[11px] text-gray-500">
              Stage B 트레이스 결과를 실행 아키텍처에 색상/지표로 겹쳐서 확인합니다.
            </div>
            <div className="mt-2 flex flex-wrap gap-1">
              {PRESETS.map((p) => (
                <button
                  key={p.key}
                  onClick={() => setResultView(p.key)}
                  className={`text-xs px-2 py-1 rounded border ${
                    resultView === p.key
                      ? 'border-blue-500 bg-blue-50 text-blue-700'
                      : 'border-gray-300 text-gray-600 hover:bg-gray-50'
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>
            {executionGraph?.available_scenarios?.length ? (
              <div className="mt-2 flex items-center gap-1 flex-wrap">
                {executionGraph.available_scenarios.map((name) => (
                  <button
                    key={name}
                    onClick={() => {
                      setSelectedScenario(name)
                      loadExecutionGraph(name).catch(() => {})
                    }}
                    className={`text-[11px] px-2 py-0.5 rounded border ${
                      executionGraph.selected_scenario === name
                        ? 'border-blue-500 bg-blue-50 text-blue-700'
                        : 'border-gray-300 text-gray-600 hover:bg-gray-50'
                    }`}
                  >
                    {name}
                  </button>
                ))}
              </div>
            ) : (
              <div className="mt-2 text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded px-2 py-1.5">
                Stage B 시나리오를 먼저 실행하면 아키텍처 오버레이를 확인할 수 있습니다.
              </div>
            )}
          </div>

          <ExecutionArchitectureGraph
            payload={executionGraph}
            overlayView={resultView}
            loading={executionGraphLoading}
            error={executionGraphError}
            onRefresh={() => {
              loadExecutionGraph(selectedScenario || undefined).catch(() => {})
            }}
          />
        </div>
      )}
    </div>
  )
}
