import { PLAYBACK, type ViewId } from './types'
import type { Logger } from './logger'
import { metrics } from './metrics'

const EOS_GRACE_MS = 3000

type BufferState = 'created' | 'attaching' | 'ready' | 'closed'

/** MediaBuffer 依赖注入(MSE 源/编解码/视角/主时钟/日志) */
export interface MediaBufferDeps {
  mediaSource: MediaSource
  codec: string
  view: ViewId
  getClock: () => number
  logger: Logger
}

/** MediaBuffer 句柄(入队/终止/背压查询/销毁) */
export interface MediaBuffer {
  push: (data: ArrayBuffer) => void
  end: () => void
  kick: () => void
  getBufferedEnd: () => number
  getQueueDepth: () => number
  destroy: () => void
}

/**
 * 创建 MSE SourceBuffer 封装(状态机 + append 队列 + trim + 背压 + EOS 宽限).
 * @param deps MSE 源与运行依赖
 * @returns 缓冲句柄; 重复 init 段由调用方去重后 `push`
 */
export function createMediaBuffer(deps: MediaBufferDeps): MediaBuffer {
  const { mediaSource: ms, codec, view, getClock, logger } = deps
  const log = (level: 'debug' | 'info' | 'warn' | 'error', msg: string, ...args: unknown[]) =>
    logger[level](`[${view}] ${msg}`, ...args)

  let sb: SourceBuffer | null = null
  let state: BufferState = 'created'
  const queue: ArrayBuffer[] = []
  let pending = false
  let ended = false
  let endedWanted = false
  let eosTimer: ReturnType<typeof setTimeout> | null = null
  let trimming = false
  let failCount = 0

  const onSourceOpen = () => {
    if (state !== 'attaching') return
    try {
      sb = ms.addSourceBuffer(codec)
      sb.mode = 'segments'
      state = 'ready'
      log('info', `addSourceBuffer OK ${codec} (segments)`)
      sb.addEventListener('updateend', onUpdateEnd)
      sb.addEventListener('error', (e) => log('error', 'SourceBuffer error', e))
      pump()
    } catch (e) {
      state = 'closed'
      log('error', 'addSourceBuffer 失败:', e)
    }
  }

  const triggerEOS = () => {
    if (eosTimer) {
      clearTimeout(eosTimer)
      eosTimer = null
    }
    eosTimer = setTimeout(() => {
      eosTimer = null
      ended = true
      state = 'closed'
      try {
        if (ms.readyState === 'open') ms.endOfStream()
      } catch {}
    }, EOS_GRACE_MS)
    log('info', `EOS 宽限 ${EOS_GRACE_MS}ms 启动`)
  }

  const cancelEOS = () => {
    if (eosTimer) {
      clearTimeout(eosTimer)
      eosTimer = null
      endedWanted = false
    }
    log('info', 'EOS 宽限取消(新媒体段到达)')
  }

  const onUpdateEnd = () => {
    if (state !== 'ready') return
    pending = false
    if (trimming) {
      trimming = false
      pump()
      maybeTrim()
    } else {
      maybeTrim()
      pump()
    }
    if (endedWanted && !ended && queue.length === 0 && !pending && sb && !sb.updating) {
      triggerEOS()
    }
  }

  function tryRemove(start: number, end: number): boolean {
    if (!sb || sb.updating || end - start < 0.01) return false
    trimming = true
    try {
      sb.remove(start, end)
      return true
    } catch {
      trimming = false
      return false
    }
  }

  function maybeTrim() {
    if (!sb || sb.updating || state !== 'ready') return
    const t = getClock()
    if (t < 10) return
    const n = sb.buffered.length
    if (n === 0) return
    const cutHead = t - PLAYBACK.TRIM_HEAD_KEEP_SEC
    for (let i = 0; i < n; i++) {
      const s = sb.buffered.start(i),
        e = sb.buffered.end(i)
      if (e <= cutHead) {
        if (tryRemove(s, e)) return
        continue
      }
      if (s < cutHead) {
        if (tryRemove(s, cutHead)) return
        continue
      }
      break
    }
  }

  function forceTrimTail() {
    if (!sb || sb.updating || state !== 'ready') return
    const t = getClock()
    const n = sb.buffered.length
    if (n === 0) return
    const cutTail = t + PLAYBACK.TRIM_TAIL_KEEP_SEC
    for (let i = 0; i < n; i++) {
      const s = sb.buffered.start(i),
        e = sb.buffered.end(i)
      if (s >= cutTail) {
        if (tryRemove(s, e)) return
        continue
      }
      if (e > cutTail) {
        if (tryRemove(cutTail, e)) return
        continue
      }
    }
  }

  function pump() {
    if (pending || !sb || sb.updating || queue.length === 0 || state !== 'ready') return

    {
      const bufEnd = sb.buffered.length ? sb.buffered.end(sb.buffered.length - 1) : 0
      if (bufEnd - getClock() > PLAYBACK.APPEND_LEAD_SEC) return
    }
    const buf = queue[0]
    pending = true
    try {
      sb.appendBuffer(buf)
      queue.shift()
      failCount = 0
    } catch (e: unknown) {
      pending = false
      const name = (e as { name?: string })?.name
      if (name === 'QuotaExceededError') {
        metrics.incr('quotaErrors')
        log('warn', 'appendBuffer 配额满, 主动 trim')
        forceTrimTail()
        return
      }
      metrics.incr('appendFail')
      failCount++
      log('warn', 'appendBuffer 失败:', e)
      if (failCount > 3) {
        queue.shift()
        failCount = 0
        metrics.incr('droppedSegments')
      }
    }
  }

  ms.addEventListener('sourceopen', onSourceOpen)
  state = 'attaching'

  return {
    push: (data: ArrayBuffer) => {
      if (state === 'closed') {
        if (!sb || ms.readyState === 'closed') return
        log('warn', 'EOS 已触发后又收到媒体段, 复活接收')
        state = 'ready'
        ended = false
        endedWanted = false
      }
      if (eosTimer) cancelEOS()
      queue.push(data)
      pump()
    },
    end: () => {
      if (ended || endedWanted) return
      if (eosTimer) {
        clearTimeout(eosTimer)
        eosTimer = null
      }
      endedWanted = true

      pump()
      if (queue.length === 0 && !pending && sb && !sb.updating) triggerEOS()
    },
    getBufferedEnd: () =>
      sb && sb.buffered.length > 0 ? sb.buffered.end(sb.buffered.length - 1) : 0,
    getQueueDepth: () => queue.length,
    kick: () => {
      pump()
    },
    destroy: () => {
      state = 'closed'
      queue.length = 0
      if (eosTimer) {
        clearTimeout(eosTimer)
        eosTimer = null
      }
      ms.removeEventListener('sourceopen', onSourceOpen)
      if (sb)
        try {
          sb.removeEventListener('updateend', onUpdateEnd)
        } catch {}
      try {
        if (ms.readyState === 'open') ms.endOfStream()
      } catch {}
    }
  }
}
