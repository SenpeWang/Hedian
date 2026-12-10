<script setup lang="ts">
import { ref } from 'vue'
import type { PeopleState, GazeState, NotifyEvent } from '../types'
import { useScrollBottom } from '../composables/useScrollBottom'

const props = defineProps<{
  people: PeopleState
  gaze: GazeState
  events: NotifyEvent[]
  fmt: (s: number) => string
}>()

const flowEl = ref<HTMLElement | null>(null)
useScrollBottom(flowEl, () => props.events.length)

function peopleColor(): string {
  const n =
    typeof props.people.count === 'number'
      ? props.people.count
      : parseInt(String(props.people.count), 10)
  if (isNaN(n) || n === 0) return '#ff4d4d'
  if (n >= 3) return '#00ff88'
  return '#ffaa00'
}

function gazeFocusCount(): number | string {
  if (!props.gaze.hasHeads) return '--'
  return props.gaze.anyInRoi ? props.gaze.headsCount : 0
}

function gazeFocusColor(): string {
  const val = gazeFocusCount()
  if (val === '--') return '#6b7a90'
  const n = Number(val)
  if (n >= 2) return '#00ff88'
  if (n === 1) return '#ffaa00'
  return '#ff4d4d'
}

function awayPct() {
  return Math.min(100, (props.gaze.awayDuration / 60) * 100).toFixed(0)
}
</script>

<template>
  <div class="panel">
    <div class="panel-title">📊 系统通知</div>

    <div class="status-stats">
      <div class="stat-grid">
        <div class="stat-block">
          <div class="stat-block-label">👥 监控室</div>
          <div class="stat-block-content">
            <span class="stat-val" :style="{ color: peopleColor() }">{{ people.count }}</span>
            <span class="stat-unit">人</span>
          </div>
        </div>
        <div class="stat-block">
          <div class="stat-block-label">👁️ 凝视状态</div>
          <div class="stat-block-content">
            <span class="stat-val" :style="{ color: gazeFocusColor() }">
              {{ gazeFocusCount() }}
            </span>
            <span class="stat-unit">人专注</span>
          </div>
          <div v-if="gaze.hasHeads && !gaze.anyInRoi" class="gaze-progress-wrap">
            <div class="gaze-progress-track">
              <div
                class="gaze-progress-bar"
                :style="{
                  width: awayPct() + '%',
                  background: gaze.awayDuration >= 60 ? '#ff4d4d' : '#ffaa00'
                }"
              ></div>
            </div>
            <span
              class="gaze-progress-text"
              :style="{ color: gaze.awayDuration >= 60 ? '#ff4d4d' : '#94a3b8' }"
            >
              {{ gaze.awayDuration >= 60 ? '⚠️ ' : '' }}{{ Math.round(gaze.awayDuration) }}/60S
            </span>
          </div>
        </div>
      </div>
    </div>

    <div ref="flowEl" class="flow-events">
      <div
        v-for="ev in events"
        :key="ev.key"
        class="flow-event"
        :style="{ borderLeftColor: ev.color }"
      >
        <span class="ts">[{{ fmt(ev.sec) }}]</span>
        <span :style="{ color: ev.color }">{{ ev.text }}</span>
      </div>
    </div>
  </div>
</template>
