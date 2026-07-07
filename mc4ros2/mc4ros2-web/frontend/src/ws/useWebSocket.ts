import { useEffect, useRef, useCallback, useState } from 'react'
import type { WsEvent, WsLogEvent, WsProgressEvent } from '../types'

interface UseWebSocketReturn {
  logs: WsLogEvent[]
  progress: Record<string, number>
  isConnected: boolean
  clearLogs: () => void
}

export function useWebSocket(sessionId: string | null): UseWebSocketReturn {
  const [logs, setLogs] = useState<WsLogEvent[]>([])
  const [progress, setProgress] = useState<Record<string, number>>({})
  const [isConnected, setIsConnected] = useState(false)
  const wsRef = useRef<WebSocket | null>(null)
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const connect = useCallback(() => {
    if (!sessionId) return

    const wsProto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const url = `${wsProto}://${window.location.host}/ws/session/${sessionId}/logs`
    const ws = new WebSocket(url)
    wsRef.current = ws

    ws.onopen = () => {
      setIsConnected(true)
    }

    ws.onmessage = (evt) => {
      try {
        const msg: WsEvent = JSON.parse(evt.data)
        if (msg.type === 'log') {
          setLogs((prev) => [...prev.slice(-500), msg as WsLogEvent])
        } else if (msg.type === 'progress') {
          const p = msg as WsProgressEvent
          setProgress((prev) => ({ ...prev, [p.stage]: p.pct }))
        }
        // Other event types (artifact, warning, stage_complete, stage_failed)
        // are dispatched via a custom event for components to listen to
        window.dispatchEvent(new CustomEvent('ws:pipeline', { detail: msg }))
      } catch {
        // ignore parse errors
      }
    }

    ws.onclose = () => {
      setIsConnected(false)
      // Auto-reconnect after 3 seconds
      reconnectTimer.current = setTimeout(connect, 3000)
    }

    ws.onerror = () => {
      ws.close()
    }
  }, [sessionId])

  useEffect(() => {
    connect()
    return () => {
      reconnectTimer.current && clearTimeout(reconnectTimer.current)
      wsRef.current?.close()
    }
  }, [connect])

  const clearLogs = useCallback(() => setLogs([]), [])

  return { logs, progress, isConnected, clearLogs }
}
