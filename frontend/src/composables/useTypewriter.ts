import { ref, watch, onBeforeUnmount, type Ref } from 'vue'
import type { SegCard } from '../types'

function parseReportContent(text: string): { think: string; report: string } {
  if (!text) return { think: '', report: '' }
  const thinkMatch = text.match(/<think>([\s\S]*?)(?:<\/think>|$)/i)
  const think = thinkMatch ? thinkMatch[1].trim() : ''
  const report = text.replace(/<think>[\s\S]*?(?:<\/think>|$)/gi, '').trim()
  return { think, report }
}

/**
 * 慢速逐字打字机: setInterval 驱动, 模拟大模型流式输出.
 * streamBuffer 按 chunk 累积(后端到达), shownLen 逐字追赶; 追完 + reportText 到达 → 切 streaming=false.
 * 停止条件: 所有卡片转完成态才停(防 chunk 续到时 timer 已停致卡死).
 * @param cards 报告卡片列表(响应式)
 * @param step 逐字间隔毫秒数, 默认 60ms(~16 字/秒)
 * @returns `shownLen` 各卡片已展示长度 / `shownText` 按字段截取当前应展示文本
 */
export function useTypewriter(cards: Ref<SegCard[]>, step = 60) {
  const shownLen = ref<Record<string, number>>({})
  let timerId: ReturnType<typeof setInterval> | null = null

  function tick() {
    for (const card of cards.value) {
      if (!card.streaming) continue
      const full = card.streamBuffer || card.reportText || ''
      const cur = shownLen.value[card.flowId] || 0
      if (cur < full.length) {
        shownLen.value[card.flowId] = Math.min(cur + 1, full.length)
      } else if (card.reportText) {
        card.streaming = false
      }
    }

    if (!cards.value.some((c) => c.streaming) && timerId !== null) {
      clearInterval(timerId)
      timerId = null
    }
  }

  watch(
    () => cards.value.some((c) => c.streaming),
    (has) => {
      if (has && timerId === null) timerId = setInterval(tick, step)
    },
    { immediate: true }
  )

  onBeforeUnmount(() => {
    if (timerId !== null) clearInterval(timerId)
  })

  function shownText(card: SegCard, field: 'think' | 'report'): string {
    const raw = card.streamBuffer || card.reportText || ''
    if (!raw) return ''
    if (!card.streaming) return parseReportContent(raw)[field]
    const len = shownLen.value[card.flowId] || 0
    return parseReportContent(raw.slice(0, Math.min(len, raw.length)))[field]
  }

  return { shownLen, shownText }
}
