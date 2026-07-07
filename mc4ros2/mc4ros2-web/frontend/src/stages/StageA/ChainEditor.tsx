import { useState } from 'react'
import type { ChainDef } from '../../types'

interface ChainEditorProps {
  chains: ChainDef[]
  onChange: (chains: ChainDef[]) => void
}

const PRIORITIES = ['critical', 'high', 'medium', 'low'] as const
const TRIGGER_TYPES = ['timer', 'topic', 'service'] as const

function priorityColor(p: string) {
  switch (p) {
    case 'critical': return 'bg-red-100 text-red-800'
    case 'high':     return 'bg-orange-100 text-orange-800'
    case 'medium':   return 'bg-yellow-100 text-yellow-800'
    default:         return 'bg-gray-100 text-gray-600'
  }
}

function sourceLabel(src: string) {
  switch (src) {
    case 'llm':  return { label: 'LLM', cls: 'bg-purple-100 text-purple-700' }
    case 'auto': return { label: 'Auto', cls: 'bg-blue-100 text-blue-700' }
    default:     return { label: 'User', cls: 'bg-green-100 text-green-700' }
  }
}

interface ChainCardProps {
  chain: ChainDef
  onEdit: () => void
  onDelete: () => void
}

function ChainCard({ chain, onEdit, onDelete }: ChainCardProps) {
  const src = sourceLabel(chain.source)
  return (
    <div className="border border-gray-200 rounded-lg p-3 bg-white hover:shadow-sm transition-shadow">
      <div className="flex items-start justify-between gap-2">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-medium text-sm text-gray-800 truncate">{chain.name}</span>
            <span className={`text-xs px-1.5 py-0.5 rounded font-medium ${priorityColor(chain.priority)}`}>
              {chain.priority}
            </span>
            <span className={`text-xs px-1.5 py-0.5 rounded font-medium ${src.cls}`}>
              {src.label}
            </span>
          </div>
          <div className="text-xs text-gray-500 mt-1">
            deadline: <span className="font-mono">{chain.deadline_ms} ms</span>
            {chain.trigger.period_ms && (
              <span className="ml-3">period: <span className="font-mono">{chain.trigger.period_ms} ms</span></span>
            )}
          </div>
          <div className="text-xs text-gray-400 mt-1">
            {chain.nodes.length > 0 && (
              <span className="mr-3">노드: {chain.nodes.join(' → ')}</span>
            )}
          </div>
          {chain.rationale && (
            <div className="text-xs text-gray-500 mt-1.5 italic line-clamp-2">{chain.rationale}</div>
          )}
        </div>
        <div className="flex gap-1 shrink-0">
          <button
            onClick={onEdit}
            className="text-xs px-2 py-1 text-gray-500 hover:text-gray-800 hover:bg-gray-100 rounded"
          >
            편집
          </button>
          <button
            onClick={onDelete}
            className="text-xs px-2 py-1 text-red-400 hover:text-red-600 hover:bg-red-50 rounded"
          >
            삭제
          </button>
        </div>
      </div>
    </div>
  )
}

interface EditModalProps {
  chain: ChainDef
  onSave: (chain: ChainDef) => void
  onCancel: () => void
}

function EditModal({ chain: initial, onSave, onCancel }: EditModalProps) {
  const [chain, setChain] = useState<ChainDef>({ ...initial })

  function set<K extends keyof ChainDef>(k: K, v: ChainDef[K]) {
    setChain(c => ({ ...c, [k]: v }))
  }

  return (
    <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
      <div className="bg-white rounded-xl shadow-2xl w-full max-w-lg mx-4 p-5">
        <h3 className="font-semibold text-gray-800 mb-4">체인 편집</h3>
        <div className="space-y-3">
          <label className="block">
            <span className="text-xs text-gray-500">체인 이름</span>
            <input
              className="mt-1 block w-full border border-gray-300 rounded px-2 py-1.5 text-sm"
              value={chain.name}
              onChange={e => set('name', e.target.value)}
            />
          </label>
          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <span className="text-xs text-gray-500">우선순위</span>
              <select
                className="mt-1 block w-full border border-gray-300 rounded px-2 py-1.5 text-sm"
                value={chain.priority}
                onChange={e => set('priority', e.target.value)}
              >
                {PRIORITIES.map(p => <option key={p} value={p}>{p}</option>)}
              </select>
            </label>
            <label className="block">
              <span className="text-xs text-gray-500">Deadline (ms)</span>
              <input
                type="number"
                className="mt-1 block w-full border border-gray-300 rounded px-2 py-1.5 text-sm"
                value={chain.deadline_ms}
                onChange={e => set('deadline_ms', Number(e.target.value))}
              />
            </label>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <span className="text-xs text-gray-500">트리거 타입</span>
              <select
                className="mt-1 block w-full border border-gray-300 rounded px-2 py-1.5 text-sm"
                value={chain.trigger.type}
                onChange={e => set('trigger', { ...chain.trigger, type: e.target.value })}
              >
                {TRIGGER_TYPES.map(t => <option key={t} value={t}>{t}</option>)}
              </select>
            </label>
            {chain.trigger.type === 'timer' && (
              <label className="block">
                <span className="text-xs text-gray-500">Period (ms)</span>
                <input
                  type="number"
                  className="mt-1 block w-full border border-gray-300 rounded px-2 py-1.5 text-sm"
                  value={chain.trigger.period_ms ?? ''}
                  onChange={e => set('trigger', { ...chain.trigger, period_ms: Number(e.target.value) })}
                />
              </label>
            )}
          </div>
          <label className="block">
            <span className="text-xs text-gray-500">노드 (쉼표로 구분)</span>
            <input
              className="mt-1 block w-full border border-gray-300 rounded px-2 py-1.5 text-sm font-mono"
              value={chain.nodes.join(', ')}
              onChange={e => set('nodes', e.target.value.split(',').map(s => s.trim()).filter(Boolean))}
            />
          </label>
          <label className="block">
            <span className="text-xs text-gray-500">근거 (rationale)</span>
            <textarea
              rows={2}
              className="mt-1 block w-full border border-gray-300 rounded px-2 py-1.5 text-sm resize-none"
              value={chain.rationale}
              onChange={e => set('rationale', e.target.value)}
            />
          </label>
        </div>
        <div className="flex justify-end gap-2 mt-4">
          <button
            onClick={onCancel}
            className="text-sm px-4 py-1.5 border border-gray-300 rounded hover:bg-gray-50"
          >
            취소
          </button>
          <button
            onClick={() => onSave(chain)}
            className="text-sm px-4 py-1.5 bg-blue-600 text-white rounded hover:bg-blue-700"
          >
            저장
          </button>
        </div>
      </div>
    </div>
  )
}

export function ChainEditor({ chains, onChange }: ChainEditorProps) {
  const [editingIdx, setEditingIdx] = useState<number | null>(null)

  function handleSave(updated: ChainDef) {
    if (editingIdx === null) return
    const next = [...chains]
    if (editingIdx === -1) {
      next.push({ ...updated, id: `user-${Date.now()}`, source: 'user' })
    } else {
      next[editingIdx] = updated
    }
    onChange(next)
    setEditingIdx(null)
  }

  function handleDelete(idx: number) {
    onChange(chains.filter((_, i) => i !== idx))
  }

  const emptyChain: ChainDef = {
    id: '', name: '', priority: 'medium', deadline_ms: 100,
    nodes: [], topics: [], trigger: { type: 'timer', period_ms: 100 },
    rationale: '', source: 'user',
  }

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-between mb-2">
        <span className="text-xs text-gray-500">{chains.length}개 체인</span>
        <button
          onClick={() => setEditingIdx(-1)}
          className="text-xs bg-blue-600 text-white px-2 py-1 rounded hover:bg-blue-700"
        >
          + 체인 추가
        </button>
      </div>
      <div className="flex-1 overflow-y-auto space-y-2">
        {chains.length === 0 && (
          <div className="text-center text-gray-400 text-sm py-8">
            체인 없음 — 스캔 후 자동 생성됩니다
          </div>
        )}
        {chains.map((c, i) => (
          <ChainCard
            key={c.id || i}
            chain={c}
            onEdit={() => setEditingIdx(i)}
            onDelete={() => handleDelete(i)}
          />
        ))}
      </div>
      {editingIdx !== null && (
        <EditModal
          chain={editingIdx === -1 ? emptyChain : chains[editingIdx]}
          onSave={handleSave}
          onCancel={() => setEditingIdx(null)}
        />
      )}
    </div>
  )
}
