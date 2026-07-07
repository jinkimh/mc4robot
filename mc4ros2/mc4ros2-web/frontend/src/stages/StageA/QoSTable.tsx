import { useState } from 'react'
import type { TopicInfo } from '../../types'

interface QoSTableProps {
  topics: TopicInfo[]
  onUpdate: (updated: TopicInfo[]) => void
}

const RELIABILITY_OPTS = ['reliable', 'best_effort']
const DURABILITY_OPTS = ['volatile', 'transient_local']

function QosCell({
  value,
  options,
  onChange,
}: {
  value: string
  options: string[]
  onChange: (v: string) => void
}) {
  return (
    <select
      className="text-xs border-0 bg-transparent focus:outline-none focus:ring-1 focus:ring-blue-400 rounded px-1"
      value={value}
      onChange={e => onChange(e.target.value)}
    >
      {options.map(o => (
        <option key={o} value={o}>{o}</option>
      ))}
    </select>
  )
}

export function QoSTable({ topics, onUpdate }: QoSTableProps) {
  const [search, setSearch] = useState('')

  function updateTopic(idx: number, patch: Partial<TopicInfo['qos']>) {
    const next = topics.map((t, i) =>
      i === idx ? { ...t, qos: { ...t.qos, ...patch } } : t
    )
    onUpdate(next)
  }

  const filtered = topics.filter(t =>
    t.name.toLowerCase().includes(search.toLowerCase())
  )

  return (
    <div className="flex flex-col h-full">
      <div className="mb-2">
        <input
          className="w-full text-xs border border-gray-300 rounded px-2 py-1 focus:outline-none focus:ring-1 focus:ring-blue-400"
          placeholder="토픽 검색..."
          value={search}
          onChange={e => setSearch(e.target.value)}
        />
      </div>
      <div className="flex-1 overflow-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="text-left text-gray-500 border-b border-gray-200 sticky top-0 bg-white">
              <th className="py-1.5 pr-2 font-medium">토픽</th>
              <th className="py-1.5 pr-2 font-medium">타입</th>
              <th className="py-1.5 pr-2 font-medium">Reliability</th>
              <th className="py-1.5 pr-2 font-medium">Durability</th>
              <th className="py-1.5 pr-2 font-medium">Depth</th>
              <th className="py-1.5 pr-2 font-medium">Deadline(ms)</th>
            </tr>
          </thead>
          <tbody>
            {filtered.length === 0 && (
              <tr>
                <td colSpan={6} className="text-center text-gray-400 py-6">
                  {topics.length === 0 ? '스캔 후 토픽 목록이 표시됩니다' : '검색 결과 없음'}
                </td>
              </tr>
            )}
            {filtered.map((topic, i) => {
              const realIdx = topics.indexOf(topic)
              return (
                <tr key={topic.name} className={`border-b border-gray-100 ${i % 2 === 0 ? 'bg-white' : 'bg-gray-50'}`}>
                  <td className="py-1 pr-2 font-mono text-gray-700 max-w-[160px] truncate" title={topic.name}>
                    {topic.name}
                  </td>
                  <td className="py-1 pr-2 text-gray-400 max-w-[120px] truncate" title={topic.type}>
                    {topic.type.split('/').pop()}
                  </td>
                  <td className="py-1 pr-2">
                    <QosCell
                      value={topic.qos.reliability}
                      options={RELIABILITY_OPTS}
                      onChange={v => updateTopic(realIdx, { reliability: v })}
                    />
                  </td>
                  <td className="py-1 pr-2">
                    <QosCell
                      value={topic.qos.durability}
                      options={DURABILITY_OPTS}
                      onChange={v => updateTopic(realIdx, { durability: v })}
                    />
                  </td>
                  <td className="py-1 pr-2">
                    <input
                      type="number"
                      className="w-14 text-xs border border-transparent hover:border-gray-300 focus:border-blue-400 focus:outline-none rounded px-1 bg-transparent"
                      value={topic.qos.depth}
                      onChange={e => updateTopic(realIdx, { depth: Number(e.target.value) })}
                    />
                  </td>
                  <td className="py-1 pr-2">
                    <input
                      type="number"
                      className="w-16 text-xs border border-transparent hover:border-gray-300 focus:border-blue-400 focus:outline-none rounded px-1 bg-transparent"
                      value={topic.qos.deadline_ms ?? ''}
                      placeholder="—"
                      onChange={e => updateTopic(realIdx, { deadline_ms: e.target.value ? Number(e.target.value) : undefined })}
                    />
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
