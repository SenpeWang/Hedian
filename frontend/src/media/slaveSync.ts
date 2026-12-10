import { metrics } from './metrics'

const CONTENT_OFFSET_SEC = 0

const FRAME_DEADZONE = 0.02

const SERVO_GAIN = 2.0

const SERVO_CLAMP = 0.15

const URGENT_MAX = 1.25
const URGENT_MIN = 0.75

const HARD_SYNC_SEC = 0.3

const SEEK_COOLDOWN_MS = 500

const MASTER_FROZEN_FRAMES = 30

const AHEAD_PAUSE_SEC = 1.0

export interface SlaveSyncState {
  overEndSince: number
  lastMasterSec: number
  frozenFrames: number
  frozenPaused: boolean
  lastSeekAt: number
  aheadPaused: boolean
}

/**
 * 创建 pop 从动路锁步状态(跨帧记忆).
 * @returns 全字段归零的初始状态对象
 */
export function createSlaveSyncState(): SlaveSyncState {
  return {
    overEndSince: 0,
    lastMasterSec: -1,
    frozenFrames: 0,
    frozenPaused: false,
    lastSeekAt: 0,
    aheadPaused: false
  }
}

/**
 * mediaUrl 重建(流重置)时清状态.
 * @param state 待复位的锁步状态对象
 */
export function resetSlaveSync(state: SlaveSyncState): void {
  state.overEndSince = 0
  state.lastMasterSec = -1
  state.frozenFrames = 0
  state.frozenPaused = false
  state.lastSeekAt = 0
  state.aheadPaused = false
}

function setRate(vid: HTMLVideoElement, rate: number): void {
  if (vid.playbackRate !== rate) vid.playbackRate = rate
}

/** 位置是否落在有效缓冲内(离 range 末留 0.1s 余量) */
function inSafeZone(vid: HTMLVideoElement, sec: number): boolean {
  for (let i = 0; i < vid.buffered.length; i++) {
    if (sec >= vid.buffered.start(i) && sec <= vid.buffered.end(i) - 0.1) return true
  }
  return false
}

/** 带冷却 seek: 目标须在有效缓冲内 */
function seek(vid: HTMLVideoElement, target: number, state: SlaveSyncState): boolean {
  const now = performance.now()
  if (now - state.lastSeekAt < SEEK_COOLDOWN_MS) return false
  if (!inSafeZone(vid, target)) return false
  try {
    vid.currentTime = target
    state.lastSeekAt = now
    metrics.incr('seekCount')
    return true
  } catch {
    metrics.incr('seekFailCount')
    return false
  }
}

/** 落后对齐: seek 回 masterSec; 不可达时贴播到其前方最近 range 起点(master 后方推进必然到达) */
function catchUpSeek(vid: HTMLVideoElement, target: number, state: SlaveSyncState): boolean {
  if (seek(vid, target, state)) return true
  for (let i = 0; i < vid.buffered.length; i++) {
    const s = vid.buffered.start(i)
    if (s >= target && s <= vid.buffered.end(i) - 0.1) {
      return seek(vid, s, state)
    }
  }
  return false
}

/**
 * 每帧驱动 pop 伺服锁定主时钟.
 * @param vid 从动 video(pop)
 * @param masterSec 主时钟(front currentTime)
 * @param isPlaying 应播放标记
 * @param baseRate 基准速率(与 front 同速; 伺服在其上微调)
 * @param state 锁步状态(跨帧记忆)
 */
export function syncSlave(
  vid: HTMLVideoElement,
  masterSec: number,
  isPlaying: boolean,
  baseRate: number,
  state: SlaveSyncState
): void {
  if (Math.abs(masterSec - state.lastMasterSec) < 0.001) state.frozenFrames++
  else state.frozenFrames = 0
  state.lastMasterSec = masterSec
  if (state.frozenFrames > MASTER_FROZEN_FRAMES) {
    if (!vid.paused) {
      vid.pause()
      state.frozenPaused = true
    }
    return
  }
  if (state.frozenPaused) {
    state.frozenPaused = false
    if (isPlaying && !state.aheadPaused) vid.play().catch(() => {})
  }

  const target = masterSec + CONTENT_OFFSET_SEC
  const e = vid.currentTime - target
  metrics.set('slaveDrift', e)

  if (e > AHEAD_PAUSE_SEC && !inSafeZone(vid, target)) {
    if (!vid.paused) {
      vid.pause()
      state.aheadPaused = true
    }
    return
  }
  if (state.aheadPaused) {
    if (e <= AHEAD_PAUSE_SEC || inSafeZone(vid, target)) {
      state.aheadPaused = false
      if (isPlaying) vid.play().catch(() => {})
    } else {
      return
    }
  }

  if (vid.buffered.length > 0 && !inSafeZone(vid, vid.currentTime)) {
    if (e < 0) {
      if (catchUpSeek(vid, target, state)) {
        setRate(vid, baseRate)
        if (vid.paused && isPlaying) vid.play().catch(() => {})
        return
      }

      return
    }

    if (!vid.paused) {
      vid.pause()
      state.aheadPaused = true
    }
    return
  }

  if (vid.paused) {
    if (isPlaying && vid.buffered.length > 0) {
      const bufEnd = vid.buffered.end(vid.buffered.length - 1)
      if (Math.abs(e) > HARD_SYNC_SEC) {
        if (e < 0 && catchUpSeek(vid, target, state)) {
          setRate(vid, baseRate)
          return
        }
        if (e > 0 && seek(vid, target, state)) {
          setRate(vid, baseRate)
          return
        }
      }
      if (bufEnd - vid.currentTime > 0.3) vid.play().catch(() => {})
    }
    return
  }

  const n = vid.buffered.length
  const bufEnd = n > 0 ? vid.buffered.end(n - 1) : 0
  if (n > 0 && target > bufEnd - 0.1) {
    const now = performance.now()
    if (!state.overEndSince) state.overEndSince = now
    else if (now - state.overEndSince > 1000) {
      const tail = bufEnd - 0.1
      if (tail > vid.currentTime) {
        try {
          vid.currentTime = tail
          state.lastSeekAt = now
          metrics.incr('seekCount')
        } catch {}
      }
    }
    return
  }
  state.overEndSince = 0

  if (Math.abs(e) > HARD_SYNC_SEC) {
    if (seek(vid, target, state)) {
      setRate(vid, baseRate)
      return
    }
    if (e < 0) {
      if (catchUpSeek(vid, target, state)) {
        setRate(vid, baseRate)
        return
      }
      const urgency = Math.max(0.5, Math.min(3.0, Math.abs(e)))
      setRate(vid, baseRate * Math.min(URGENT_MAX, 1 + urgency * SERVO_GAIN * 0.5))
      return
    }

    setRate(vid, baseRate * URGENT_MIN)
    return
  }

  if (Math.abs(e) <= FRAME_DEADZONE) {
    setRate(vid, baseRate)
    return
  }
  const factor = Math.max(1 - SERVO_CLAMP, Math.min(1 + SERVO_CLAMP, 1 - e * SERVO_GAIN))
  setRate(vid, baseRate * factor)
}
