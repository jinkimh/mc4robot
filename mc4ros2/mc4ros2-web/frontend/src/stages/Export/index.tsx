import { useState, useCallback, useEffect, useRef } from 'react'
import { Export as ExportApi } from '../../api/pipeline'
import { useSessionStore } from '../../store/sessionStore'
import type { ReadinessCheck, ReadinessResult, ReadinessSeverity, ReadinessStatus } from '../../types'

type DisplayStatus = ReadinessSeverity | ReadinessStatus

function statusStyles(status: DisplayStatus) {
  switch (status) {
    case 'PASS':
      return 'border-green-200 bg-green-50 text-green-800'
    case 'WARN':
    case 'PASS_WITH_WARNINGS':
      return 'border-yellow-200 bg-yellow-50 text-yellow-800'
    case 'FAIL':
      return 'border-red-200 bg-red-50 text-red-800'
    case 'INFO':
      return 'border-slate-200 bg-slate-50 text-slate-700'
  }
}

function canExport(readiness: ReadinessResult | null) {
  if (!readiness) return false
  const hasFail = readiness.checks.some((check) => check.status === 'FAIL')
  const hasUnacknowledgedWarn = readiness.checks.some(
    (check) => check.status === 'WARN' && !check.acknowledged,
  )
  return !hasFail && !hasUnacknowledgedWarn
}

function generationCheckIds(readiness: ReadinessResult | null, selectedWarnings: Set<string>) {
  const checkIds = new Set(selectedWarnings)
  readiness?.checks.forEach((check) => {
    if (check.status === 'WARN' && check.acknowledged) {
      checkIds.add(check.check_id)
    }
  })
  return Array.from(checkIds)
}

function CheckRow({
  check,
  selected,
  onToggle,
}: {
  check: ReadinessCheck
  selected: boolean
  onToggle: (id: string) => void
}) {
  const canAcknowledge = check.status === 'WARN' && !check.acknowledged
  const affectedTarget = [check.affected_artifact, check.affected_entity].filter(Boolean).join(' / ')

  return (
    <div className={`border rounded-lg px-4 py-3 ${statusStyles(check.status)}`}>
      <div className="flex items-start gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-mono font-semibold">{check.status}</span>
            <span className="text-sm font-medium text-slate-900 break-all">{check.check_id}</span>
            {check.acknowledged && (
              <span className="text-xs font-medium text-yellow-700">Acknowledged</span>
            )}
          </div>
          <div className="mt-1 text-sm text-slate-700">{check.message}</div>
          {affectedTarget && (
            <div className="mt-1 text-xs text-slate-500 break-all">{affectedTarget}</div>
          )}
          {check.uncertainty_flags.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1">
              {check.uncertainty_flags.map((flag) => (
                <span
                  key={flag}
                  className="border border-yellow-300 bg-white px-2 py-0.5 text-xs text-yellow-800 break-all"
                >
                  {flag}
                </span>
              ))}
            </div>
          )}
          {check.recommended_action && (
            <div className="mt-2 text-xs text-slate-600">{check.recommended_action}</div>
          )}
        </div>
        {canAcknowledge && (
          <label className="flex shrink-0 items-center gap-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={selected}
              onChange={() => onToggle(check.check_id)}
              className="h-4 w-4"
            />
            <span>Acknowledge</span>
          </label>
        )}
      </div>
    </div>
  )
}

export function ExportPanel() {
  const { activeSession } = useSessionStore()
  const sessionId = activeSession?.session_id ?? null
  const currentSessionIdRef = useRef<string | null>(sessionId)
  currentSessionIdRef.current = sessionId

  const [readiness, setReadiness] = useState<ReadinessResult | null>(null)
  const [selectedWarnings, setSelectedWarnings] = useState<Set<string>>(new Set())
  const [bundleReady, setBundleReady] = useState(false)
  const [checking, setChecking] = useState(false)
  const [seeding, setSeeding] = useState(false)
  const [acknowledging, setAcknowledging] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const failCount = readiness?.checks.filter((check) => check.status === 'FAIL').length ?? 0
  const warnCount = readiness?.checks.filter((check) => check.status === 'WARN').length ?? 0
  const unacknowledgedWarnCount =
    readiness?.checks.filter((check) => check.status === 'WARN' && !check.acknowledged).length ?? 0
  const exportEnabled = canExport(readiness)

  const refreshReadiness = useCallback(async () => {
    const requestSessionId = sessionId
    if (!requestSessionId) return
    setChecking(true)
    setError(null)
    try {
      const result = await ExportApi.readiness(requestSessionId)
      if (currentSessionIdRef.current !== requestSessionId) return
      setReadiness(result)
      setSelectedWarnings(new Set())
      setBundleReady(false)
    } catch (e) {
      if (currentSessionIdRef.current !== requestSessionId) return
      setError(e instanceof Error ? e.message : 'Readiness check failed')
    } finally {
      if (currentSessionIdRef.current === requestSessionId) {
        setChecking(false)
      }
    }
  }, [sessionId])

  const toggleWarning = useCallback((checkId: string) => {
    setSelectedWarnings((current) => {
      const next = new Set(current)
      if (next.has(checkId)) next.delete(checkId)
      else next.add(checkId)
      return next
    })
  }, [])

  const loadDemoSeed = useCallback(async () => {
    const requestSessionId = sessionId
    if (!requestSessionId) return
    setSeeding(true)
    setError(null)
    try {
      await ExportApi.loadDemoSeed(requestSessionId)
      if (currentSessionIdRef.current !== requestSessionId) return
      const result = await ExportApi.readiness(requestSessionId)
      if (currentSessionIdRef.current !== requestSessionId) return
      setReadiness(result)
      setSelectedWarnings(new Set())
      setBundleReady(false)
    } catch (e) {
      if (currentSessionIdRef.current !== requestSessionId) return
      setError(e instanceof Error ? e.message : 'Demo seed load failed')
    } finally {
      if (currentSessionIdRef.current === requestSessionId) {
        setSeeding(false)
      }
    }
  }, [sessionId])

  const acknowledgeSelected = useCallback(async () => {
    const requestSessionId = sessionId
    if (!requestSessionId || selectedWarnings.size === 0) return
    setAcknowledging(true)
    setError(null)
    try {
      const result = await ExportApi.acknowledge(requestSessionId, Array.from(selectedWarnings))
      if (currentSessionIdRef.current !== requestSessionId) return
      setReadiness(result)
      setSelectedWarnings(new Set())
      setBundleReady(false)
    } catch (e) {
      if (currentSessionIdRef.current !== requestSessionId) return
      setError(e instanceof Error ? e.message : 'Acknowledgement failed')
    } finally {
      if (currentSessionIdRef.current === requestSessionId) {
        setAcknowledging(false)
      }
    }
  }, [sessionId, selectedWarnings])

  const generateBundle = useCallback(async () => {
    const requestSessionId = sessionId
    if (!requestSessionId || !exportEnabled) return
    setGenerating(true)
    setError(null)
    try {
      await ExportApi.generate(requestSessionId, generationCheckIds(readiness, selectedWarnings))
      if (currentSessionIdRef.current !== requestSessionId) return
      setBundleReady(true)
    } catch (e) {
      if (currentSessionIdRef.current !== requestSessionId) return
      setError(e instanceof Error ? e.message : 'Bundle generation failed')
    } finally {
      if (currentSessionIdRef.current === requestSessionId) {
        setGenerating(false)
      }
    }
  }, [sessionId, readiness, selectedWarnings, exportEnabled])

  const downloadBundle = useCallback(() => {
    if (!sessionId) return
    window.open(ExportApi.downloadUrl(sessionId), '_blank')
  }, [sessionId])

  useEffect(() => {
    setReadiness(null)
    setSelectedWarnings(new Set())
    setBundleReady(false)
    setChecking(false)
    setSeeding(false)
    setAcknowledging(false)
    setGenerating(false)
    setError(null)
  }, [sessionId])

  useEffect(() => {
    refreshReadiness()
  }, [refreshReadiness])

  const generateTitle = !readiness
    ? 'Run readiness before generating the Stage E package'
    : failCount > 0
      ? 'Resolve FAIL checks before generating the Stage E package'
      : unacknowledgedWarnCount > 0
        ? 'Acknowledge WARN checks before generating the Stage E package'
        : ''

  return (
    <div className="flex h-full flex-col gap-4">
      <div className="flex shrink-0 items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-800">Stage E Readiness</h2>
          <p className="text-xs text-slate-500">Evidence package gate for UPPAAL/TChecker handoff</p>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2">
          <button
            onClick={loadDemoSeed}
            disabled={seeding || !sessionId}
            className="border border-blue-300 bg-blue-50 px-3 py-1.5 rounded text-xs text-blue-800 hover:bg-blue-100 disabled:opacity-50"
          >
            {seeding ? 'Loading Seed...' : 'Load Demo Seed'}
          </button>
          <button
            onClick={refreshReadiness}
            disabled={checking || !sessionId}
            className="border border-slate-300 px-3 py-1.5 rounded text-xs hover:bg-slate-50 disabled:opacity-50"
          >
            {checking ? 'Checking...' : 'Run Check'}
          </button>
          <button
            onClick={acknowledgeSelected}
            disabled={acknowledging || !sessionId || selectedWarnings.size === 0}
            className="border border-yellow-300 bg-yellow-50 px-3 py-1.5 rounded text-xs text-yellow-800 hover:bg-yellow-100 disabled:opacity-50"
          >
            {acknowledging ? 'Acknowledging...' : 'Acknowledge Selected'}
          </button>
          <button
            onClick={generateBundle}
            disabled={generating || !sessionId || !exportEnabled}
            title={generateTitle}
            className="bg-green-700 px-4 py-1.5 rounded text-sm text-white hover:bg-green-800 disabled:opacity-50"
          >
            {generating ? 'Generating...' : 'Generate ZIP'}
          </button>
          {bundleReady && (
            <button
              onClick={downloadBundle}
              className="bg-blue-700 px-4 py-1.5 rounded text-sm text-white hover:bg-blue-800"
            >
              Download
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="shrink-0 border border-red-200 bg-red-50 px-3 py-2 rounded text-xs text-red-700">
          {error}
        </div>
      )}

      {readiness && (
        <div className="grid shrink-0 grid-cols-2 gap-3 lg:grid-cols-4">
          <div className={`border rounded-lg p-3 ${statusStyles(readiness.overall_status)}`}>
            <div className="text-xs font-medium">Overall</div>
            <div className="mt-1 text-lg font-semibold break-words">{readiness.overall_status}</div>
          </div>
          <div className="border border-red-200 bg-red-50 rounded-lg p-3 text-red-800">
            <div className="text-xs font-medium">Fail</div>
            <div className="mt-1 text-lg font-semibold">{failCount}</div>
          </div>
          <div className="border border-yellow-200 bg-yellow-50 rounded-lg p-3 text-yellow-800">
            <div className="text-xs font-medium">Warn</div>
            <div className="mt-1 text-lg font-semibold">{warnCount}</div>
          </div>
          <div className="border border-slate-200 bg-white rounded-lg p-3 text-slate-800">
            <div className="text-xs font-medium">Unacknowledged Warn</div>
            <div className="mt-1 text-lg font-semibold">{unacknowledgedWarnCount}</div>
          </div>
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-auto space-y-2">
        {!readiness && !checking && (
          <div className="flex h-40 items-center justify-center border border-dashed border-slate-300 rounded-lg text-sm text-slate-400">
            Select a session to run readiness checks
          </div>
        )}
        {checking && !readiness && (
          <div className="flex h-40 items-center justify-center border border-dashed border-slate-300 rounded-lg text-sm text-slate-400">
            Loading readiness checks...
          </div>
        )}
        {readiness?.checks.map((check) => (
          <CheckRow
            key={check.check_id}
            check={check}
            selected={selectedWarnings.has(check.check_id)}
            onToggle={toggleWarning}
          />
        ))}
      </div>

      {bundleReady && (
        <div className="shrink-0 border border-blue-200 bg-blue-50 rounded-lg p-4 text-xs text-blue-800">
          <div className="font-medium mb-1">Bundle generated</div>
          <div className="text-blue-700">
            The Stage E ZIP package is ready for download and includes the latest readiness result.
          </div>
        </div>
      )}
    </div>
  )
}
