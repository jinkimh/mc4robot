import { useCallback, useEffect, useMemo, useState } from 'react'
import { StageA } from '../../api/pipeline'
import type { WorkspaceNode, WorkspaceTreeResponse } from '../../types'

interface WorkspaceBrowserProps {
  sessionId: string | null
  refreshToken?: string | number | null
  selectedPath?: string
  onSelectPath?: (relPath: string) => void
  widthPx?: number
}

export function WorkspaceBrowser({
  sessionId,
  refreshToken = null,
  selectedPath = '',
  onSelectPath,
  widthPx = 300,
}: WorkspaceBrowserProps) {
  const [tree, setTree] = useState<WorkspaceTreeResponse | null>(null)
  const [expanded, setExpanded] = useState<Set<string>>(new Set(['']))
  const [loadingTree, setLoadingTree] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const refreshTree = useCallback(async () => {
    if (!sessionId) {
      setTree(null)
      onSelectPath?.('')
      setExpanded(new Set(['']))
      return
    }
    setLoadingTree(true)
    setError(null)
    try {
      const data = await StageA.workspaceTree(sessionId, 7, 250)
      const t = data as WorkspaceTreeResponse
      setTree(t)
      setExpanded(new Set(['']))
      onSelectPath?.('')
    } catch (e) {
      setTree(null)
      setError(e instanceof Error ? e.message : '워크스페이스 트리 로드 실패')
    } finally {
      setLoadingTree(false)
    }
  }, [sessionId, onSelectPath])

  useEffect(() => {
    refreshTree().catch(() => {})
  }, [refreshTree, refreshToken])

  const toggleDir = (relPath: string) => {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(relPath)) next.delete(relPath)
      else next.add(relPath)
      return next
    })
  }

  const lines = useMemo(() => {
    const out: Array<{ node: WorkspaceNode; depth: number }> = []
    const walk = (node: WorkspaceNode, depth: number) => {
      out.push({ node, depth })
      if (node.kind !== 'dir') return
      if (!expanded.has(node.rel_path)) return
      for (const child of node.children ?? []) walk(child, depth + 1)
    }
    if (tree?.tree) walk(tree.tree, 0)
    return out
  }, [tree, expanded])

  return (
    <aside
      className="shrink-0 border-r border-gray-200 bg-white flex flex-col overflow-hidden"
      style={{ width: `${widthPx}px` }}
    >
      <div className="px-3 py-2 border-b border-gray-200 bg-gray-50">
        <div className="flex items-center justify-between">
          <div className="text-sm font-semibold text-gray-700">분석 대상 프로젝트</div>
          <button
            onClick={() => refreshTree()}
            disabled={!sessionId || loadingTree}
            className="text-xs border border-gray-300 rounded px-2 py-0.5 hover:bg-white disabled:opacity-50"
          >
            새로고침
          </button>
        </div>
        {tree && (
          <div className="text-xs text-gray-500 mt-1">
            {tree.root_name} · {tree.node_count.toLocaleString()} nodes
          </div>
        )}
      </div>

      {!sessionId && (
        <div className="p-3 text-xs text-gray-400">세션을 먼저 선택하세요.</div>
      )}

      {sessionId && (
        <div className="flex-1 overflow-auto p-2">
          {loadingTree && <div className="text-xs text-gray-400">트리 로드 중...</div>}
          {error && <div className="text-xs text-red-600">{error}</div>}
          {!loadingTree && !error && lines.length === 0 && (
            <div className="text-xs text-gray-400">워크스페이스 파일이 없습니다.</div>
          )}
          {lines.map(({ node, depth }) => {
            const isDir = node.kind === 'dir'
            const isOpen = expanded.has(node.rel_path)
            const isSelected = selectedPath === node.rel_path
            return (
              <div
                key={`${node.rel_path}-${node.kind}`}
                className={`text-xs rounded px-1 py-0.5 cursor-pointer ${
                  isSelected ? 'bg-blue-100 text-blue-800' : 'hover:bg-gray-100 text-gray-700'
                }`}
                style={{ paddingLeft: `${6 + depth * 14}px` }}
                onClick={() => {
                  if (isDir) toggleDir(node.rel_path)
                  else onSelectPath?.(node.rel_path)
                }}
                title={node.rel_path}
              >
                <span className="mr-1">
                  {isDir ? (isOpen ? '📂' : '📁') : '📄'}
                </span>
                {node.name}
                {node.truncated && <span className="ml-1 text-amber-600">(truncated)</span>}
              </div>
            )
          })}
        </div>
      )}
    </aside>
  )
}
