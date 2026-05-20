import type { WsMessage } from '@/api/types'
import { resolveWsOverrideUrl } from '@/utils/publicApiBase'
import { getWorkspaceSlug } from '@/utils/workspace'

export type WsConnectionHandler = (connected: boolean) => void

/**
 * 连接 /ws/tasks，断线后指数退避重连（最大 30s）。
 */
function wsUrl(): string {
  const override = resolveWsOverrideUrl()
  if (override) return override
  const path = (import.meta.env.VITE_WS_PATH as string | undefined)?.trim() || '/ws/tasks'
  const p = path.startsWith('/') ? path : `/${path}`
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
  const ws = getWorkspaceSlug()
  const q = ws && ws !== 'default' ? `?workspace=${encodeURIComponent(ws)}` : ''
  return `${proto}//${location.host}${p}${q}`
}

export function connectTaskWs(
  onMessage: (msg: WsMessage) => void,
  opts?: { onConnectionChange?: WsConnectionHandler },
): () => void {
  const url = wsUrl()

  let ws: WebSocket | null = null
  let closed = false
  let attempt = 0
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null

  const clearTimer = () => {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer)
      reconnectTimer = null
    }
  }

  const scheduleReconnect = () => {
    if (closed) return
    clearTimer()
    attempt += 1
    const base = 1000
    const cap = 30_000
    const exp = Math.min(cap, base * Math.pow(2, Math.min(attempt - 1, 5)))
    const jitter = Math.floor(Math.random() * 400)
    reconnectTimer = window.setTimeout(connect, exp + jitter)
  }

  function connect() {
    if (closed) return
    clearTimer()
    try {
      ws = new WebSocket(url)
    } catch {
      scheduleReconnect()
      return
    }

    ws.onopen = () => {
      attempt = 0
      opts?.onConnectionChange?.(true)
    }

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as WsMessage
        onMessage(msg)
      } catch {
        /* ignore */
      }
    }

    ws.onclose = () => {
      opts?.onConnectionChange?.(false)
      ws = null
      if (!closed) scheduleReconnect()
    }

    ws.onerror = () => {
      try {
        ws?.close()
      } catch {
        /* ignore */
      }
    }
  }

  connect()

  return () => {
    closed = true
    clearTimer()
    try {
      ws?.close()
    } catch {
      /* ignore */
    }
    ws = null
  }
}
