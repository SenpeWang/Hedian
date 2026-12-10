import { ref, computed, onBeforeUnmount, type Ref } from 'vue'
import { createMediaBuffer, type MediaBuffer } from '../media/mseBuffer'
import { RateController } from '../media/rateController'
import { Scheduler } from '../media/scheduler'
import { createWsClient, type WsClient } from '../media/wsClient'
import { isReportMsg } from '../media/protocol'
import { createLogger } from '../media/logger'
import { metrics } from '../media/metrics'
import { PLAYBACK, STATUS_TRANSITIONS, type PipelineStatus, type ViewId } from '../media/types'
import { startPipeline as apiStart, stopPipeline as apiStop } from '../api/pipeline'

const log = createLogger('playback')

/**
 * 播放编排核心: 组合 media 内核(WsClient/MediaBuffer/RateController/RetentionCenter/Scheduler).
 * 职责: 管线状态机 / 主时钟 / 媒体 URL / 速率 / 消息路由(内核→业务 store 回调注入).
 * 消息流单向: WS → 内核 → usePlayback 路由 → 业务 store(useTranscript/useNotify/useReports).
 * @param currentPlaybackSec 主时钟写入引用(由视频伺服层回报, 供业务层同步取数)
 * @returns 播放状态/进度/媒体 URL 等响应式状态, `startPipeline`/`stopPipeline`/`resetState`
 *   等控制方法, 以及业务层延迟注册口 `onBatch`/`onReport`
 */
export function usePlayback(currentPlaybackSec: Ref<number>) {
  const status = ref<PipelineStatus>('idle')
  const isPlaying = computed(() => status.value === 'running' || status.value === 'starting')
  const totalDuration = ref(0)
  const globalSec = ref(0)
  const viewSecs = ref({ front: 0, pop: 0, voice: 0 })
  const playbackRate = ref(1.0)
  const frontMediaUrl = ref('')
  const popMediaUrl = ref('')

  const visEnded: Record<ViewId, boolean> = { front: false, pop: false }

  const rateController = new RateController()
  const scheduler = new Scheduler(250)
  let frontBuf: MediaBuffer | null = null
  let popBuf: MediaBuffer | null = null
  const _visInitSeen: Record<ViewId, boolean> = { front: false, pop: false }

  let batchHandler: ((raw: Record<string, unknown>) => void) | null = null
  let reportHandler: ((msg: Record<string, unknown>) => void) | null = null

  function setStatus(next: PipelineStatus): void {
    const from = status.value
    if (from === next) return
    if (!STATUS_TRANSITIONS[from].includes(next)) {
      log.warn(`非法状态转换: ${from} → ${next}(允许: ${STATUS_TRANSITIONS[from].join(',')})`)
    }
    status.value = next
  }

  function initMSE(): void {
    frontBuf?.destroy()
    popBuf?.destroy()
    if (frontMediaUrl.value) {
      try {
        URL.revokeObjectURL(frontMediaUrl.value)
      } catch {}
    }
    if (popMediaUrl.value) {
      try {
        URL.revokeObjectURL(popMediaUrl.value)
      } catch {}
    }

    const frontMS = new MediaSource()
    frontMediaUrl.value = URL.createObjectURL(frontMS)
    frontBuf = createMediaBuffer({
      mediaSource: frontMS,
      codec: 'video/mp4; codecs="avc1.42E01E"',
      view: 'front',
      getClock: () => currentPlaybackSec.value,
      logger: log
    })
    const popMS = new MediaSource()
    popMediaUrl.value = URL.createObjectURL(popMS)
    popBuf = createMediaBuffer({
      mediaSource: popMS,
      codec: 'video/mp4; codecs="avc1.42E01E"',
      view: 'pop',
      getClock: () => currentPlaybackSec.value,
      logger: log
    })
  }

  function onVisFrame(frame: {
    view: ViewId
    type: 'init' | 'media' | 'end'
    data: ArrayBuffer
  }): void {
    const buf = frame.view === 'front' ? frontBuf : popBuf
    if (!buf) {
      log.error(`no buffer for ${frame.view}, 丢弃 ${frame.type} 段(后端不补发 media!)`)
      return
    }
    if (frame.type === 'init') {
      if (_visInitSeen[frame.view]) return
      _visInitSeen[frame.view] = true
      log.info(`INIT ${frame.view} len=${frame.data.byteLength}`)
      buf.push(frame.data)
      return
    }
    if (frame.type === 'end') {
      log.info(`END ${frame.view}(供给终止, 移出限速)`)
      visEnded[frame.view] = true
      buf.end()
      return
    }
    buf.push(frame.data)
  }

  function onJson(msg: Record<string, unknown>): void {
    if (!msg) return
    const source = msg.source as string | undefined

    if (source === 'status') {
      const total = msg.totalDuration as number | undefined
      const gs = msg.globalSec as number | undefined
      const st = msg.status as PipelineStatus | undefined
      if (total && total > 0) totalDuration.value = total
      if (gs != null && gs > 0) globalSec.value = gs
      if (st) setStatus(st)
      return
    }
    if (source === 'done' || (msg.meta && (msg.meta as { source?: string }).source === 'done')) {
      setStatus('done')

      if (totalDuration.value > 0) globalSec.value = totalDuration.value
      return
    }
    if (isReportMsg(msg)) {
      reportHandler?.(msg)
      return
    }

    if (msg.globalSec != null) globalSec.value = msg.globalSec as number
    if (msg.totalDuration && (msg.totalDuration as number) > 0)
      totalDuration.value = msg.totalDuration as number
    const st = msg.sourceTimes as Record<string, number> | undefined
    if (st)
      viewSecs.value = {
        front: st.front ?? viewSecs.value.front,
        pop: st.pop ?? viewSecs.value.pop,
        voice: st.voice ?? viewSecs.value.voice
      }
    batchHandler?.(msg)
  }

  const wsClient: WsClient = createWsClient({
    url: () => `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws/data`,
    onVisFrame,
    onJson
  })

  let _supplyLast: { front: number; pop: number; voice: number } | null = null
  let _supplyLastTime = 0
  let _supplyEma = 1.0

  const _progSeen: Record<string, number> = {}
  const _stallSince: Record<string, number> = {}
  function pathAlive(key: string, sec: number, clock: number, nowMs: number): boolean {
    const seen = _progSeen[key]
    if (seen !== undefined && sec <= seen) {
      if (!_stallSince[key]) _stallSince[key] = nowMs
      else if (nowMs - _stallSince[key] > PLAYBACK.SOURCE_STALL_MS && sec < clock - 3) return false
    } else {
      _progSeen[key] = sec
      delete _stallSince[key]
    }
    return true
  }

  function rateTick(): void {
    frontBuf?.kick()
    popBuf?.kick()
    const t = currentPlaybackSec.value
    const now = performance.now()
    if (t > 0) {
      const voiceDone = totalDuration.value > 0 && viewSecs.value.voice >= totalDuration.value - 5
      const levels: number[] = []
      if (frontBuf && !visEnded.front) levels.push(frontBuf.getBufferedEnd() - t)
      if (popBuf && !visEnded.pop) levels.push(popBuf.getBufferedEnd() - t)
      if (!voiceDone && pathAlive('voice', viewSecs.value.voice, t, now)) {
        levels.push(viewSecs.value.voice - t)
      }

      const ends = {
        front: frontBuf && !visEnded.front ? frontBuf.getBufferedEnd() : null,
        pop: popBuf && !visEnded.pop ? popBuf.getBufferedEnd() : null,
        voice: null
      } as Record<string, number | null>
      if (!_supplyLast) {
        _supplyLast = { front: ends.front ?? 0, pop: ends.pop ?? 0, voice: ends.voice ?? 0 }
        _supplyLastTime = now
      } else if (now - _supplyLastTime > 1000) {
        const dt = (now - _supplyLastTime) / 1000
        const rates: number[] = []
        for (const k of ['front', 'pop', 'voice'] as const) {
          const e = ends[k]
          if (e != null && e > 0) {
            rates.push(Math.max(0, (e - _supplyLast[k]) / dt + playbackRate.value))
          }
        }
        if (rates.length) {
          const bottleneck = Math.min(1.5, Math.min(...rates))
          _supplyEma = _supplyEma * 0.7 + bottleneck * 0.3
        }
        _supplyLast = { front: ends.front ?? 0, pop: ends.pop ?? 0, voice: ends.voice ?? 0 }
        _supplyLastTime = now
      }
      playbackRate.value = rateController.update(levels, playbackRate.value, _supplyEma)
    }

    metrics.set('clock', currentPlaybackSec.value)
    metrics.set('rate', playbackRate.value)
    metrics.set('bufferLevel', {
      front: frontBuf ? Math.max(0, frontBuf.getBufferedEnd() - currentPlaybackSec.value) : 0,
      pop: popBuf ? Math.max(0, popBuf.getBufferedEnd() - currentPlaybackSec.value) : 0
    })
    metrics.set('queueDepth', {
      front: frontBuf?.getQueueDepth() ?? 0,
      pop: popBuf?.getQueueDepth() ?? 0
    })
    metrics.flush()
  }

  scheduler.every(PLAYBACK.RATE_TICK_MS, rateTick)

  let lastReportSec = 0
  let lastReportReal = 0
  function reportPlaybackProgress(currentSec: number): void {
    currentPlaybackSec.value = currentSec
    const now = performance.now()
    if (Math.abs(currentSec - lastReportSec) < 0.5 && now - lastReportReal < 500) return
    lastReportSec = currentSec
    lastReportReal = now
    wsClient.sendReport(currentSec)
  }

  const progress = computed(() =>
    status.value === 'done'
      ? 100
      : totalDuration.value > 0
        ? Math.min(100, (globalSec.value / totalDuration.value) * 100)
        : 0
  )

  function fmt(s?: number): string {
    if (s === undefined || s === null || isNaN(s)) return '00:00'
    const m = Math.floor(s / 60),
      sec = Math.floor(s % 60)
    return `${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}`
  }

  function resetState(): void {
    totalDuration.value = 0
    globalSec.value = 0
    playbackRate.value = 1.0
    viewSecs.value = { front: 0, pop: 0, voice: 0 }
    visEnded.front = false
    visEnded.pop = false
    _visInitSeen.front = false
    _visInitSeen.pop = false

    for (const k of Object.keys(_progSeen)) delete _progSeen[k]
    for (const k of Object.keys(_stallSince)) delete _stallSince[k]
    currentPlaybackSec.value = 0
    lastReportSec = 0
    lastReportReal = 0
    metrics.reset()
    initMSE()
  }

  async function startPipeline(): Promise<void> {
    setStatus('starting')
    try {
      await apiStart()
      setStatus('running')
    } catch (err) {
      log.error('启动失败:', err)
      setStatus('idle')
    }
  }

  async function stopPipeline(): Promise<void> {
    try {
      await apiStop()
    } catch (e) {
      log.error('停止请求失败:', e)
    }
    setStatus('stopped')
  }

  function onBatch(fn: (raw: Record<string, unknown>) => void): void {
    batchHandler = fn
  }
  function onReport(fn: (msg: Record<string, unknown>) => void): void {
    reportHandler = fn
  }

  initMSE()
  wsClient.connect()
  scheduler.start()
  onBeforeUnmount(() => {
    scheduler.stop()
    wsClient.destroy()
    frontBuf?.destroy()
    popBuf?.destroy()
    if (frontMediaUrl.value) {
      try {
        URL.revokeObjectURL(frontMediaUrl.value)
      } catch {}
    }
    if (popMediaUrl.value) {
      try {
        URL.revokeObjectURL(popMediaUrl.value)
      } catch {}
    }
  })

  return {
    status,
    isPlaying,
    progress,
    fmt,
    currentPlaybackSec,
    playbackRate,
    totalDuration,
    globalSec,
    frontMediaUrl,
    popMediaUrl,

    startPipeline,
    stopPipeline,
    resetState,
    reportPlaybackProgress,

    onBatch,
    onReport
  }
}
