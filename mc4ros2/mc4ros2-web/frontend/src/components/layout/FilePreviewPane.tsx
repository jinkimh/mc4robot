import { useEffect, useState } from 'react'
import { StageA } from '../../api/pipeline'
import type { WorkspaceFilePreview } from '../../types'

interface FilePreviewPaneProps {
  sessionId: string | null
  relPath: string
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function FilePreviewPane({ sessionId, relPath }: FilePreviewPaneProps) {
  const [preview, setPreview] = useState<WorkspaceFilePreview | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!sessionId || !relPath) {
      setPreview(null)
      setLoading(false)
      setError(null)
      return
    }

    let mounted = true
    setLoading(true)
    setError(null)
    StageA.workspaceFile(sessionId, relPath)
      .then((data) => {
        if (!mounted) return
        setPreview(data as WorkspaceFilePreview)
      })
      .catch((e) => {
        if (!mounted) return
        setPreview(null)
        setError(e instanceof Error ? e.message : '파일 미리보기 로드 실패')
      })
      .finally(() => {
        if (!mounted) return
        setLoading(false)
      })

    return () => {
      mounted = false
    }
  }, [sessionId, relPath])

  return (
    <section className="flex-1 min-w-0 flex flex-col overflow-hidden bg-white">
      <div className="h-10 shrink-0 border-b border-gray-200 bg-gray-50 px-4 flex items-center">
        <div className="text-sm font-medium text-gray-700 truncate">
          {relPath || '파일 미리보기'}
        </div>
      </div>

      <div className="flex-1 overflow-auto p-4">
        {!sessionId && (
          <div className="text-sm text-gray-400">세션을 먼저 선택하세요.</div>
        )}
        {sessionId && !relPath && (
          <div className="text-sm text-gray-400">왼쪽에서 파일을 선택하면 여기서 미리볼 수 있습니다.</div>
        )}
        {sessionId && relPath && loading && (
          <div className="text-sm text-gray-400">파일 로드 중...</div>
        )}
        {sessionId && relPath && !loading && error && (
          <div className="text-sm text-red-600">{error}</div>
        )}
        {sessionId && relPath && !loading && !error && preview && (
          <div className="space-y-2">
            <div className="text-xs text-gray-500">
              {formatBytes(preview.size_bytes)}
            </div>
            {preview.is_binary ? (
              <div className="text-sm text-gray-500">바이너리 파일은 미리보기를 지원하지 않습니다.</div>
            ) : (
              <pre className="text-[12px] leading-5 font-mono whitespace-pre-wrap break-words text-gray-800 bg-[#f8f8f8] border border-gray-200 rounded-md p-4">
                {preview.content ?? ''}
              </pre>
            )}
            {preview.truncated && (
              <div className="text-xs text-amber-700">미리보기는 앞부분만 표시됩니다.</div>
            )}
          </div>
        )}
      </div>
    </section>
  )
}
