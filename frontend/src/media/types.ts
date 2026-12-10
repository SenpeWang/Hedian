/** 播放内核可调参数收口(秒/毫秒/速率上下限, 全部只读) */
export const PLAYBACK = {
  TRIM_HEAD_KEEP_SEC: 8,
  TRIM_TAIL_KEEP_SEC: 180,
  APPEND_LEAD_SEC: 90,

  MAX_PENDING_REPORTS: 100,
  RATE_TICK_MS: 500,
  SOURCE_STALL_MS: 20000,
  RATE_MIN: 0.2,
  RATE_MAX: 1.0
} as const

/** 视角标识: front(正面, 主时钟) / pop(操作盘, 从动) */
export type ViewId = 'front' | 'pop'

/** 管线状态机状态 */
export type PipelineStatus = 'idle' | 'starting' | 'running' | 'done' | 'stopped'

/**
 * 管线状态机合法转换表(非法转换 dev 告警, 防状态悄悄漂移).
 * idle→running/done: 页面刷新时后端仍在跑/已完成, 从 status 快照恢复的场景
 */
export const STATUS_TRANSITIONS: Record<PipelineStatus, PipelineStatus[]> = {
  idle: ['starting', 'stopped', 'running', 'done'],
  starting: ['running', 'idle', 'stopped'],
  running: ['done', 'stopped', 'idle'],
  done: ['starting', 'idle', 'stopped'],
  stopped: ['starting', 'idle']
}

/** WS 二进制帧协议: [1字节 channel][1字节 type] + payload */
export const VIS_CHANNEL = { front: 0, pop: 1 } as const
/** WS 二进制帧段类型码 */
export const VIS_TYPE = { init: 0, media: 1, end: 2 } as const
/** 可视化段类型(init=配置头 / media=fMP4 段 / end=供给终止) */
export type VisSegType = 'init' | 'media' | 'end'
