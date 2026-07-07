import type { SessionMeta, StageStatus } from '../../types'

interface SidebarProps {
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
  const base = 'text-xs px-2 py-0.5 rounded font-medium'
  switch (status) {
    case 'complete': return <span className={`${base} bg-green-100 text-green-800`}>✅ 완료</span>
    case 'running':  return <span className={`${base} bg-blue-100 text-blue-800 animate-pulse`}>⏳ 실행 중</span>
    case 'failed':   return <span className={`${base} bg-red-100 text-red-800`}>❌ 실패</span>
    case 'cancelled': return <span className={`${base} bg-yellow-100 text-yellow-800`}>🟨 취소됨</span>
    default:         return <span className={`${base} bg-gray-100 text-gray-500`}>⬜ 대기</span>
  }
}

export function Sidebar({ session, activeStage, onStageSelect }: SidebarProps) {
  return (
    <aside className="w-56 shrink-0 bg-gray-50 border-r border-gray-200 flex flex-col">
      <div className="p-4 border-b border-gray-200">
        <h1 className="text-sm font-bold text-gray-800">MC4ROS2</h1>
        <p className="text-xs text-gray-500 mt-0.5">Pipeline Dashboard</p>
        {session && (
          <div className="mt-2 text-xs text-gray-600 truncate">
            Session: <code className="font-mono">{session.session_id.slice(0, 8)}</code>
          </div>
        )}
      </div>

      {/* Readiness */}
      {session && (
        <div className="px-4 py-3 border-b border-gray-200">
          <div className="flex justify-between text-xs text-gray-600 mb-1">
            <span>Stage E 준비도</span>
            <span className="font-medium">{session.readiness_pct}%</span>
          </div>
          <div className="h-2 bg-gray-200 rounded-full overflow-hidden">
            <div
              className="h-full bg-blue-500 transition-all"
              style={{ width: `${session.readiness_pct}%` }}
            />
          </div>
        </div>
      )}

      {/* Stage list */}
      <nav className="flex-1 overflow-y-auto p-2">
        {STAGES.map(({ key, label, desc }) => {
          const stageInfo = session?.stages[key]
          const isActive = activeStage === key
          return (
            <button
              key={key}
              onClick={() => onStageSelect(key)}
              className={`w-full text-left px-3 py-2.5 rounded-lg mb-1 transition-colors ${
                isActive
                  ? 'bg-blue-600 text-white'
                  : 'hover:bg-gray-100 text-gray-700'
              }`}
            >
              <div className="text-sm font-medium">{label}</div>
              <div className={`text-xs mt-0.5 ${isActive ? 'text-blue-100' : 'text-gray-400'}`}>
                {desc}
              </div>
              {stageInfo && (
                <div className="mt-1">
                  {stageBadge(stageInfo.status)}
                </div>
              )}
            </button>
          )
        })}
      </nav>
    </aside>
  )
}
