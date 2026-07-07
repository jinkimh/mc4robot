import type { SessionMeta, StageStatus } from '../../types'

interface StageTopNavProps {
  session: SessionMeta | null
  activeStage: string
  onStageSelect: (stage: string) => void
}

const STAGES = [
  { key: 'A', label: 'A — 인벤토리', desc: 'graph.json / chains.yaml' },
  { key: 'B', label: 'B — 트레이싱', desc: 'LTTng 세션 실행' },
  { key: 'C', label: 'C — 상한 추정', desc: 'tasks.yaml 생성' },
  { key: 'D', label: 'D — 캘리브레이션', desc: 'arrival_model.yaml' },
  { key: 'export', label: 'Export → E', desc: 'Stage E 번들' },
]

function stageBadge(status: StageStatus) {
  const base = 'text-xs px-2 py-0.5 rounded font-medium whitespace-nowrap'
  switch (status) {
    case 'complete': return <span className={`${base} bg-green-100 text-green-800`}>✅ 완료</span>
    case 'running': return <span className={`${base} bg-blue-100 text-blue-800 animate-pulse`}>⏳ 실행 중</span>
    case 'failed': return <span className={`${base} bg-red-100 text-red-800`}>❌ 실패</span>
    case 'cancelled': return <span className={`${base} bg-yellow-100 text-yellow-800`}>🟨 취소됨</span>
    default: return <span className={`${base} bg-gray-100 text-gray-500`}>⬜ 대기</span>
  }
}

export function StageTopNav({ session, activeStage, onStageSelect }: StageTopNavProps) {
  return (
    <nav className="border-b border-gray-200 bg-gray-50 px-3 py-2 shrink-0 overflow-x-auto">
      <div className="flex items-stretch gap-2 min-w-max">
        {STAGES.map(({ key, label, desc }) => {
          const stageInfo = session?.stages[key]
          const isActive = activeStage === key
          return (
            <button
              key={key}
              onClick={() => onStageSelect(key)}
              className={`w-[220px] text-left rounded-lg border px-3 py-2 transition-colors ${
                isActive
                  ? 'bg-blue-600 border-blue-600 text-white'
                  : 'bg-white border-gray-200 text-gray-700 hover:bg-gray-100'
              }`}
            >
              <div className="text-sm font-semibold">{label}</div>
              <div className={`text-xs mt-0.5 ${isActive ? 'text-blue-100' : 'text-gray-500'}`}>{desc}</div>
              <div className="mt-2">
                {stageInfo ? stageBadge(stageInfo.status) : <span className="text-xs text-gray-400">⬜ 대기</span>}
              </div>
            </button>
          )
        })}
      </div>
    </nav>
  )
}
