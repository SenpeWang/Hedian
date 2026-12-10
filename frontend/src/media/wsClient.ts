import { parseVisFrame, type VisFrame } from './protocol'
import { PLAYBACK } from './types'
import { createLogger } from './logger'
import { metrics } from './metrics'

const log = createLogger('ws')

/** WsClient 依赖注入(连接地址与两条消息分发回调) */
export interface WsClientDeps {
  url: () => string
  onVisFrame: (frame: VisFrame) => void
  onJson: (msg: Record<string, unknown>) => void
}

/** WS 客户端句柄(连接/上报/销毁) */
export interface WsClient {
  connect: () => void
  /** 播放点上报(供后端 wait_playback_reached); 非 OPEN 时入有界缓冲 */
  sendReport: (sec: number) => void
  destroy: () => void
}

/**
 * 创建 WS 客户端: 指数退避重连 + 有界播放点上报缓冲 + 消息分发(二进制/文本双通道).
 * @param deps 连接地址工厂与消息分发回调
 * @returns 客户端句柄; `destroy` 后不再重连(显式生命周期)
 */
export function createWsClient(deps: WsClientDeps): WsClient {
  const { url, onVisFrame, onJson } = deps
  let socket: WebSocket | null = null
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null
  let reconnectAttempts = 0
  let destroyed = false
  const pendingReports: number[] = []

  function scheduleReconnect() {
    if (destroyed || reconnectTimer) return
    reconnectAttempts++
    metrics.incr('reconnects')
    const delay = Math.min(30000, 1000 * 2 ** Math.min(reconnectAttempts, 5))
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null
      connect()
    }, delay)
  }

  function connect() {
    if (destroyed) return
    if (
      socket &&
      (socket.readyState === WebSocket.CONNECTING || socket.readyState === WebSocket.OPEN)
    )
      return
    try {
      socket = new WebSocket(url())
    } catch {
      scheduleReconnect()
      return
    }
    socket.binaryType = 'arraybuffer'

    socket.onopen = () => {
      reconnectAttempts = 0
      if (reconnectTimer) {
        clearTimeout(reconnectTimer)
        reconnectTimer = null
      }

      while (pendingReports.length && socket) {
        const s = pendingReports.shift()!
        try {
          socket.send(
            JSON.stringify({ type: 'playback_progress', current_sec: Number(s.toFixed(2)) })
          )
        } catch {
          pendingReports.unshift(s)
          break
        }
      }
    }
    socket.onmessage = (evt) => {
      try {
        if (evt.data instanceof ArrayBuffer) {
          const frame = parseVisFrame(new Uint8Array(evt.data))
          if (frame) onVisFrame(frame)
        } else if (typeof evt.data === 'string') {
          onJson(JSON.parse(evt.data))
        }
      } catch (err) {
        log.warn('处理消息失败:', err)
      }
    }
    socket.onerror = () => {}
    socket.onclose = () => {
      socket = null
      scheduleReconnect()
    }
  }

  return {
    connect,
    sendReport: (sec: number) => {
      const payload = JSON.stringify({
        type: 'playback_progress',
        current_sec: Number(sec.toFixed(2))
      })
      if (socket && socket.readyState === WebSocket.OPEN) {
        try {
          socket.send(payload)
        } catch {
          pendingReports.push(sec)
        }
      } else {
        pendingReports.push(sec)
        if (pendingReports.length > PLAYBACK.MAX_PENDING_REPORTS) pendingReports.shift()
      }
    },
    destroy: () => {
      destroyed = true
      if (reconnectTimer) {
        clearTimeout(reconnectTimer)
        reconnectTimer = null
      }
      if (socket) {
        socket.onopen = null
        socket.onmessage = null
        socket.onerror = null
        socket.onclose = null
        try {
          socket.close()
        } catch {}
        socket = null
      }
      pendingReports.length = 0
    }
  }
}
