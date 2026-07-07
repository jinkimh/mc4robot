import { useEffect, useRef, useState } from 'react'
import type { WsLogEvent } from '../../types'

interface LogPanelProps {
  logs: WsLogEvent[]
  isConnected: boolean
  onClear: () => void
}

const levelColor: Record<string, string> = {
  info:  'text-gray-300',
  warn:  'text-yellow-400',
  error: 'text-red-400',
}

function formatTs(ts: number) {
  return new Date(ts).toISOString().slice(11, 23)
}

export function LogPanel({ logs, isConnected, onClear }: LogPanelProps) {
  const bottomRef = useRef<HTMLDivElement>(null)
  const [search, setSearch] = useState('')
  const [activeLevels, setActiveLevels] = useState<Set<string>>(new Set(['info', 'warn', 'error']))

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [logs.length])

  function toggleLevel(level: string) {
    setActiveLevels(prev => {
      const next = new Set(prev)
      if (next.has(level)) next.delete(level)
      else next.add(level)
      return next
    })
  }

  const filtered = logs.filter(log => {
    if (!activeLevels.has(log.level ?? 'info')) return false
    if (search && !log.msg.toLowerCase().includes(search.toLowerCase())) return false
    return true
  })

  function saveLog() {
    const text = logs
      .map(log => `[${formatTs(log.ts)}] [${(log.level ?? 'info').toUpperCase()}] ${log.msg}`)
      .join('\n')
    const blob = new Blob([text], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `run_${Date.now()}.log`
    a.click()
    URL.revokeObjectURL(url)
  }

  const levelBtnClass = (level: string) =>
    `text-xs px-1.5 py-0.5 rounded font-mono border transition-colors ${
      activeLevels.has(level)
        ? 'border-gray-500 ' + (levelColor[level] ?? 'text-gray-300')
        : 'border-gray-700 text-gray-600'
    }`

  return (
    <div className="border-t border-gray-200 bg-gray-900 flex flex-col" style={{ height: 180 }}>
      <div className="flex items-center justify-between px-3 py-1 border-b border-gray-700 gap-2 flex-wrap">
        <div className="flex items-center gap-2">
          <span
            className={`w-2 h-2 rounded-full ${isConnected ? 'bg-green-400' : 'bg-red-500'}`}
          />
          <span className="text-xs text-gray-400 font-mono">
            {isConnected ? 'WS 연결됨' : 'WS 끊김 (재연결 중...)'}
          </span>
          {(['info', 'warn', 'error'] as const).map(lvl => (
            <button key={lvl} onClick={() => toggleLevel(lvl)} className={levelBtnClass(lvl)}>
              {lvl.toUpperCase()}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <input
            type="text"
            placeholder="검색..."
            value={search}
            onChange={e => setSearch(e.target.value)}
            className="text-xs bg-gray-800 border border-gray-700 rounded px-2 py-0.5 text-gray-300 placeholder-gray-600 focus:outline-none focus:border-gray-500 w-32"
          />
          <button
            onClick={saveLog}
            className="text-xs text-gray-500 hover:text-gray-300 transition-colors"
          >
            저장
          </button>
          <button
            onClick={onClear}
            className="text-xs text-gray-500 hover:text-gray-300 transition-colors"
          >
            지우기
          </button>
        </div>
      </div>
      <div className="flex-1 overflow-y-auto px-3 py-1 font-mono text-xs">
        {filtered.map((log, i) => (
          <div key={i} className={`${levelColor[log.level] ?? 'text-gray-300'} leading-5`}>
            <span className="text-gray-600 mr-2">{formatTs(log.ts)}</span>
            <span className="uppercase text-gray-500 mr-2">[{log.level}]</span>
            {log.msg}
          </div>
        ))}
        <div ref={bottomRef} />
      </div>
    </div>
  )
}
