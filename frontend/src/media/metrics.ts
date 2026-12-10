export interface PlaybackMetrics {
  appendFail: number
  quotaErrors: number
  droppedSegments: number
  reportCopiesReleased: number
  reconnects: number
  seekCount: number
  seekFailCount: number

  clock: number
  rate: number
  slaveDrift: number
  bufferLevel: { front: number; pop: number }
  queueDepth: { front: number; pop: number }
}

declare global {
  interface Window {
    __playbackMetrics?: PlaybackMetrics
  }
}

/** 运行时指标存储: 计数器累加 + 最新值快照(flush 到 window 供 devtools 排查) */
class MetricsStore {
  private data: PlaybackMetrics = {
    appendFail: 0,
    quotaErrors: 0,
    droppedSegments: 0,
    reportCopiesReleased: 0,
    reconnects: 0,
    seekCount: 0,
    seekFailCount: 0,
    clock: 0,
    rate: 1.0,
    slaveDrift: 0,
    bufferLevel: { front: 0, pop: 0 },
    queueDepth: { front: 0, pop: 0 }
  }

  /**
   * 计数器累加.
   * @param key 计数类指标键
   * @param n 增量, 默认 1
   */
  incr<K extends keyof PlaybackMetrics>(key: K, n = 1): void {
    const v = this.data[key]
    if (typeof v === 'number') (this.data[key] as number) = v + n
  }

  /**
   * 写最新值快照.
   * @param key 指标键
   * @param value 该键的当前值
   */
  set<K extends keyof PlaybackMetrics>(key: K, value: PlaybackMetrics[K]): void {
    this.data[key] = value
  }

  /** 快照刷到 window.__playbackMetrics(调度周期调用) */
  flush(): void {
    try {
      window.__playbackMetrics = {
        ...this.data,
        bufferLevel: { ...this.data.bufferLevel },
        queueDepth: { ...this.data.queueDepth }
      }
    } catch {}
  }

  reset(): void {
    this.data.appendFail = 0
    this.data.quotaErrors = 0
    this.data.droppedSegments = 0
    this.data.reportCopiesReleased = 0
    this.data.reconnects = 0
    this.data.seekCount = 0
    this.data.seekFailCount = 0
    this.data.clock = 0
    this.data.rate = 1.0
    this.data.slaveDrift = 0
    this.data.bufferLevel = { front: 0, pop: 0 }
    this.data.queueDepth = { front: 0, pop: 0 }
    this.flush()
  }
}

/** 模块级指标单例(全内核共享) */
export const metrics = new MetricsStore()
