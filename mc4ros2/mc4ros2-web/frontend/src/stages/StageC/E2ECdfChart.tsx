import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip,
  ReferenceLine, ResponsiveContainer, Legend,
} from 'recharts'
import type { E2EResult } from '../../types'

interface Props {
  results: E2EResult[]
}

function statusColor(status: string) {
  switch (status) {
    case 'SAFE':      return 'text-green-600'
    case 'MARGINAL':  return 'text-yellow-600'
    case 'VIOLATED':  return 'text-red-600'
    default:          return 'text-gray-600'
  }
}

function statusBg(status: string) {
  switch (status) {
    case 'SAFE':      return 'bg-green-100 text-green-800'
    case 'MARGINAL':  return 'bg-yellow-100 text-yellow-800'
    case 'VIOLATED':  return 'bg-red-100 text-red-800'
    default:          return 'bg-gray-100 text-gray-600'
  }
}

interface ChainSummaryProps {
  result: E2EResult
  isActive: boolean
  onClick: () => void
}

function ChainSummary({ result, isActive, onClick }: ChainSummaryProps) {
  return (
    <button
      onClick={onClick}
      className={`w-full text-left p-3 rounded-lg border transition-colors ${
        isActive ? 'border-blue-400 bg-blue-50' : 'border-gray-200 hover:border-gray-300'
      }`}
    >
      <div className="flex items-center justify-between mb-1">
        <span className="text-xs font-medium text-gray-700 truncate">{result.chain_id}</span>
        <span className={`text-xs px-1.5 py-0.5 rounded font-medium ${statusBg(result.status)}`}>
          {result.status}
        </span>
      </div>
      <div className="text-xs text-gray-500 space-y-0.5">
        <div className="flex justify-between">
          <span>E2E_wc</span>
          <span className={`font-mono ${statusColor(result.status)}`}>{result.E2E_wc_ms.toFixed(1)} ms</span>
        </div>
        <div className="flex justify-between">
          <span>deadline</span>
          <span className="font-mono">{result.deadline_ms} ms</span>
        </div>
        <div className="flex justify-between">
          <span>여유</span>
          <span className={`font-mono ${result.margin_remaining_ms < 0 ? 'text-red-600' : 'text-green-600'}`}>
            {result.margin_remaining_ms.toFixed(1)} ms
          </span>
        </div>
      </div>
    </button>
  )
}

export function E2ECdfChart({ results }: Props) {
  if (results.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-gray-400 text-sm">
        E2E 분석 결과 없음
      </div>
    )
  }

  // Build CDF data from E2E results (synthetic CDF from p50/p99/wc)
  const activeChain = results[0]

  const cdfPoints = [
    { x: 0, cdf: 0 },
    { x: activeChain.E2E_p50_ms, cdf: 50 },
    { x: activeChain.E2E_p99_ms, cdf: 99 },
    { x: activeChain.E2E_wc_ms, cdf: 99.9 },
  ]

  return (
    <div className="flex h-full gap-3">
      {/* Chain list */}
      <div className="w-48 shrink-0 overflow-y-auto space-y-2">
        {results.map(r => (
          <ChainSummary
            key={r.chain_id}
            result={r}
            isActive={r === activeChain}
            onClick={() => {}}
          />
        ))}
      </div>

      {/* CDF chart */}
      <div className="flex-1">
        <div className="text-xs text-gray-500 mb-1">
          E2E 지연 CDF — <span className="font-medium">{activeChain.chain_id}</span>
        </div>
        <ResponsiveContainer width="100%" height="90%">
          <LineChart data={cdfPoints} margin={{ top: 4, right: 20, left: 0, bottom: 20 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
            <XAxis
              dataKey="x"
              type="number"
              domain={['dataMin', 'dataMax']}
              tick={{ fontSize: 9 }}
              label={{ value: 'E2E (ms)', position: 'insideBottom', offset: -10, fontSize: 10 }}
            />
            <YAxis
              domain={[0, 100]}
              tick={{ fontSize: 9 }}
              label={{ value: '누적 확률 (%)', angle: -90, position: 'insideLeft', fontSize: 10 }}
            />
            <Tooltip
              contentStyle={{ fontSize: 11 }}
              formatter={(v) => [`${v}%`, 'CDF']}
              labelFormatter={(l) => `${Number(l).toFixed(2)} ms`}
            />
            <Legend wrapperStyle={{ fontSize: 10 }} />
            <Line
              type="monotone"
              dataKey="cdf"
              stroke="#3b82f6"
              strokeWidth={2}
              dot={{ r: 3 }}
              name="CDF"
            />
            <ReferenceLine
              x={activeChain.deadline_ms}
              stroke="#ef4444"
              strokeWidth={1.5}
              strokeDasharray="4 2"
              label={{ value: 'deadline', position: 'top', fontSize: 9, fill: '#ef4444' }}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
