import { useEffect, useMemo, useRef } from 'react'
import type { StageBExecutionGraphPayload } from '../../types'

type OverlayView = 'callback_wcet' | 'executor_queue' | 'dds_latency'

interface ExecutionArchitectureGraphProps {
  payload: StageBExecutionGraphPayload | null
  overlayView: OverlayView
  loading: boolean
  error: string | null
  onRefresh: () => void
}

let cytoscapeLoaded = false

function statusColor(status: string): string {
  if (status === 'VIOLATED') return '#ef4444'
  if (status === 'MARGINAL') return '#f59e0b'
  if (status === 'SAFE') return '#10b981'
  return '#94a3b8'
}

function trimTopic(name: string): string {
  const parts = name.split('/').filter(Boolean)
  if (parts.length === 0) return name
  return parts[parts.length - 1]
}

function buildNodeMetricLabel(
  node: StageBExecutionGraphPayload['nodes'][number],
  overlayView: OverlayView,
): string {
  if (overlayView === 'callback_wcet') {
    if (!node.callback) return 'cb n/a'
    return `p99 ${node.callback.p99_us_max.toFixed(1)}us`
  }
  if (overlayView === 'executor_queue') {
    if (!node.executor) return 'exec n/a'
    return `${node.executor.execute_count}/${node.executor.ready_count}`
  }
  if (!node.dds) return 'dds n/a'
  return `pub ${node.dds.publish_count} / take ${node.dds.take_count}`
}

export function ExecutionArchitectureGraph({
  payload,
  overlayView,
  loading,
  error,
  onRefresh,
}: ExecutionArchitectureGraphProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const cyRef = useRef<unknown>(null)

  const chainSummary = useMemo(
    () => (payload?.chains ?? []).slice().sort((a, b) => a.chain_id.localeCompare(b.chain_id)),
    [payload],
  )
  const diagnostics = payload?.diagnostics ?? []

  useEffect(() => {
    if (!payload || !containerRef.current) return
    const graphPayload = payload

    async function initCy() {
      const cytoscape = (await import('cytoscape')).default
      const dagre = (await import('cytoscape-dagre')).default
      if (!cytoscapeLoaded) {
        cytoscape.use(dagre)
        cytoscapeLoaded = true
      }

      const elements: { data: Record<string, unknown> }[] = []
      const nodeIdSet = new Set(graphPayload.nodes.map((n) => n.id))
      for (const node of graphPayload.nodes) {
        elements.push({
          data: {
            id: `node:${node.id}`,
            rawId: node.id,
            label: node.label,
            metric: buildNodeMetricLabel(node, overlayView),
            status: node.chain_status ?? 'UNKNOWN',
            type: 'node',
          },
        })
      }
      for (const topic of graphPayload.topics) {
        elements.push({
          data: {
            id: topic.id,
            label: trimTopic(topic.name),
            fullName: topic.name,
            type: 'topic',
          },
        })
        for (const pub of topic.publishers) {
          if (!nodeIdSet.has(pub)) continue
          elements.push({
            data: {
              id: `e:${pub}->${topic.name}`,
              source: `node:${pub}`,
              target: topic.id,
            },
          })
        }
        for (const sub of topic.subscribers) {
          if (!nodeIdSet.has(sub)) continue
          elements.push({
            data: {
              id: `e:${topic.name}->${sub}`,
              source: topic.id,
              target: `node:${sub}`,
            },
          })
        }
      }

      if (cyRef.current) {
        ;(cyRef.current as { destroy(): void }).destroy()
      }
      const cy = cytoscape({
        container: containerRef.current,
        elements,
        style: [
          {
            selector: 'node[type="node"]',
            style: {
              'background-color': (ele: { data: (k: string) => string }) => statusColor(ele.data('status')),
              'label': 'data(label)',
              'text-wrap': 'wrap',
              'text-max-width': '120',
              'font-size': 10,
              'color': '#ffffff',
              'text-valign': 'center',
              'text-halign': 'center',
              'shape': 'roundrectangle',
              'width': 120,
              'height': 46,
              'border-width': 2,
              'border-color': '#1f2937',
            },
          },
          {
            selector: 'node[type="topic"]',
            style: {
              'background-color': '#14b8a6',
              'label': 'data(label)',
              'font-size': 9,
              'color': '#ffffff',
              'text-valign': 'center',
              'text-halign': 'center',
              'shape': 'ellipse',
              'width': 86,
              'height': 30,
            },
          },
          {
            selector: 'edge',
            style: {
              'width': 1.8,
              'line-color': '#9ca3af',
              'target-arrow-color': '#9ca3af',
              'target-arrow-shape': 'triangle',
              'curve-style': 'bezier',
            },
          },
          {
            selector: ':selected',
            style: {
              'background-color': '#0f172a',
              'line-color': '#0f172a',
              'target-arrow-color': '#0f172a',
            },
          },
        ],
        layout: {
          name: 'dagre',
          rankDir: 'LR',
          nodeSep: 48,
          rankSep: 92,
          padding: 18,
        } as any,
      })

      cy.nodes('node[type="node"]').forEach((n: { data: (k: string) => string; style: (k: string, v: string) => void }) => {
        const base = n.data('label') || ''
        const metric = n.data('metric') || ''
        n.style('label', metric ? `${base}\n${metric}` : base)
      })
      cy.fit(undefined, 24)
      cyRef.current = cy
    }

    initCy().catch(() => {})
    return () => {
      if (cyRef.current) {
        ;(cyRef.current as { destroy(): void }).destroy()
        cyRef.current = null
      }
    }
  }, [payload, overlayView])

  return (
    <div className="border border-gray-200 rounded-lg bg-white">
      <div className="px-3 py-2 border-b border-gray-200 flex items-center justify-between">
        <div>
          <div className="text-xs font-medium text-gray-700">실행 아키텍처 + Stage B 오버레이</div>
          <div className="text-[11px] text-gray-500">
            {payload?.selected_scenario ? `scenario ${payload.selected_scenario}` : 'scenario 없음'}
            {payload?.scenario_metrics?.tracepoint_preset ? ` · preset ${payload.scenario_metrics.tracepoint_preset}` : ''}
            {payload?.graph_source ? ` · source ${payload.graph_source}` : ''}
          </div>
        </div>
        <button
          onClick={onRefresh}
          className="text-[11px] border border-gray-300 px-2 py-0.5 rounded hover:bg-gray-50"
        >
          갱신
        </button>
      </div>
      <div className="px-3 py-2 text-[11px] text-gray-500 flex items-center gap-2 flex-wrap">
        <span className="inline-flex items-center gap-1"><span className="inline-block w-2.5 h-2.5 rounded-full bg-green-500" />SAFE</span>
        <span className="inline-flex items-center gap-1"><span className="inline-block w-2.5 h-2.5 rounded-full bg-amber-500" />MARGINAL</span>
        <span className="inline-flex items-center gap-1"><span className="inline-block w-2.5 h-2.5 rounded-full bg-red-500" />VIOLATED</span>
        <span className="inline-flex items-center gap-1"><span className="inline-block w-2.5 h-2.5 rounded-full bg-slate-400" />UNKNOWN</span>
        {payload?.generated_at && <span>· {new Date(payload.generated_at).toLocaleTimeString()}</span>}
        {payload?.graph_snapshot_at && <span>· graph {new Date(payload.graph_snapshot_at).toLocaleTimeString()}</span>}
      </div>
      <div className="px-3 pb-3">
        {loading && (
          <div className="h-64 flex items-center justify-center text-xs text-gray-400">그래프 로드 중...</div>
        )}
        {!loading && error && (
          <div className="h-64 flex items-center justify-center text-xs text-red-600">{error}</div>
        )}
        {!loading && !error && !payload && (
          <div className="h-64 flex items-center justify-center text-xs text-gray-400">표시할 그래프 데이터가 없습니다.</div>
        )}
        {!loading && !error && payload && (
          <>
            {diagnostics.length > 0 && (
              <div className="mb-2 rounded border border-amber-200 bg-amber-50 px-2 py-1.5 text-[11px] text-amber-800">
                {diagnostics.map((message, idx) => (
                  <div key={`${message}-${idx}`}>{message}</div>
                ))}
              </div>
            )}
            <div ref={containerRef} className="h-80 w-full border border-gray-100 rounded" />
            <div className="mt-2 max-h-28 overflow-auto border border-gray-100 rounded">
              <table className="min-w-full text-[11px]">
                <thead className="bg-gray-50 sticky top-0">
                  <tr className="text-gray-500">
                    <th className="text-left px-2 py-1 font-medium">Chain</th>
                    <th className="text-left px-2 py-1 font-medium">Status</th>
                    <th className="text-right px-2 py-1 font-medium">E2E_wc(ms)</th>
                    <th className="text-right px-2 py-1 font-medium">Margin(ms)</th>
                  </tr>
                </thead>
                <tbody>
                  {chainSummary.map((chain) => (
                    <tr key={chain.chain_id} className="border-t border-gray-100">
                      <td className="px-2 py-1 font-mono text-gray-700">{chain.chain_id}</td>
                      <td className="px-2 py-1">
                        <span
                          className={`px-1.5 py-0.5 rounded border ${
                            chain.status === 'VIOLATED'
                              ? 'bg-red-50 text-red-700 border-red-200'
                              : chain.status === 'MARGINAL'
                                ? 'bg-amber-50 text-amber-700 border-amber-200'
                                : chain.status === 'SAFE'
                                  ? 'bg-green-50 text-green-700 border-green-200'
                                  : 'bg-gray-50 text-gray-600 border-gray-200'
                          }`}
                        >
                          {chain.status}
                        </span>
                      </td>
                      <td className="px-2 py-1 text-right">{chain.e2e_wc_ms ?? '-'}</td>
                      <td className="px-2 py-1 text-right">{chain.margin_remaining_ms ?? '-'}</td>
                    </tr>
                  ))}
                  {chainSummary.length === 0 && (
                    <tr>
                      <td colSpan={4} className="px-2 py-3 text-center text-gray-400">
                        Stage C 전에는 체인 상태가 비어있을 수 있습니다.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
