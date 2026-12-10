import { PLAYBACK } from './types'

const RATE_STEP = 0.05

const RATE_DEADBAND = RATE_STEP

export class RateController {
  /**
   * @param levels 有效水位数组(未完成路的 bufferEnd/viewSec - 主时钟); 空数组=全部完成
   * @param currentRate 当前速率(EMA 基准)
   * @param supplyEstimate 供给速率估计(媒体秒/真实秒, 编排层差分采样; 默认 1.0=未知不限制)
   * @returns 新速率(clamp [RATE_MIN, RATE_MAX], 量化 0.05 档)
   */
  update(levels: number[], currentRate: number, supplyEstimate = 1.0): number {
    let target: number
    if (levels.length === 0) {
      target = 1.0
    } else {
      const minLevel = Math.min(...levels)
      if (minLevel < 1) {
        target = currentRate * 0.7
      } else {
        target = Math.min(PLAYBACK.RATE_MAX, Math.max(PLAYBACK.RATE_MIN, supplyEstimate))
        if (minLevel < 3) target = Math.min(target, currentRate)
      }
    }
    target = Math.min(PLAYBACK.RATE_MAX, Math.max(PLAYBACK.RATE_MIN, target))

    const next = Math.round((currentRate * 0.75 + target * 0.25) / RATE_STEP) * RATE_STEP
    if (Math.abs(next - currentRate) < RATE_DEADBAND) return currentRate
    return Math.min(PLAYBACK.RATE_MAX, Math.max(PLAYBACK.RATE_MIN, next))
  }
}
