import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ReferenceLine, ResponsiveContainer, Legend,
} from 'recharts'
import type { DistributionData } from '../../types'

interface Props {
  data: DistributionData
}

export function CallbackHistogram({ data }: Props) {
  const chartData = data.bins.map((bin, i) => ({
    bin: `${bin.toFixed(0)}`,
    count: data.counts[i],
  }))

  // Find C_wc bin index for reference line position
  const cwcBin = data.bins.findIndex(b => b >= data.C_wc_us)
  const cwcBinLabel = cwcBin >= 0 ? data.bins[cwcBin].toFixed(0) : undefined

  return (
    <div className="h-full">
      <div className="text-xs text-gray-500 mb-1 flex items-center gap-3">
        <span className="font-mono font-medium text-gray-700">{data.callback_name}</span>
        <span className="font-mono text-gray-500">node: {data.node_name ?? 'unknown'}</span>
        <span>C_wc: <span className="font-mono text-orange-600">{data.C_wc_us.toFixed(0)} μs</span></span>
        <span>C_p99: <span className="font-mono text-blue-600">{data.C_p99_us.toFixed(0)} μs</span></span>
        <span>n={data.sample_count}</span>
        <span className={`text-xs px-1.5 py-0.5 rounded font-medium ${
          data.confidence === 'high' ? 'bg-green-100 text-green-700' :
          data.confidence === 'medium' ? 'bg-yellow-100 text-yellow-700' :
          'bg-red-100 text-red-700'
        }`}>
          {data.confidence}
        </span>
      </div>
      <ResponsiveContainer width="100%" height="90%">
        <BarChart data={chartData} margin={{ top: 4, right: 8, left: 0, bottom: 20 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
          <XAxis
            dataKey="bin"
            tick={{ fontSize: 9 }}
            label={{ value: 'Duration (μs)', position: 'insideBottom', offset: -10, fontSize: 10 }}
          />
          <YAxis tick={{ fontSize: 9 }} />
          <Tooltip
            contentStyle={{ fontSize: 11 }}
            formatter={(v) => [v, 'count']}
            labelFormatter={(l) => `${l} μs`}
          />
          <Legend wrapperStyle={{ fontSize: 10 }} />
          <Bar dataKey="count" fill="#3b82f6" name="샘플 수" radius={[2, 2, 0, 0]} />
          {cwcBinLabel && (
            <ReferenceLine
              x={cwcBinLabel}
              stroke="#f97316"
              strokeWidth={2}
              strokeDasharray="4 2"
              label={{ value: 'C_wc', position: 'top', fontSize: 9, fill: '#f97316' }}
            />
          )}
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
