<script setup lang="ts">
import { ref, watch, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { createSlaveSyncState, syncSlave, resetSlaveSync } from '../media/slaveSync'

const props = withDefaults(
  defineProps<{
    title: string
    mediaUrl?: string
    isMuted?: boolean
    viewType: 'front' | 'pop'
    isPlaying: boolean
    playbackRate?: number
    playbackSec?: number
  }>(),
  {
    isMuted: false
  }
)

const emit = defineEmits<{
  progress: [sec: number]
  ended: []
}>()

const videoRef = ref<HTMLVideoElement | null>(null)
let animationFrameId: number | null = null
const slaveState = createSlaveSyncState()

let startedOnce = false

function stepRenderLoop() {
  const vid = videoRef.value
  if (vid) {
    if (props.viewType === 'front') {
      if (vid.paused && props.isPlaying && vid.buffered.length > 0) {
        const bufEnd = vid.buffered.end(vid.buffered.length - 1)
        const need = startedOnce ? 0.3 : 2
        if (bufEnd - vid.currentTime > need) {
          vid
            .play()
            .then(() => {
              startedOnce = true
            })
            .catch(() => {})
        }
      }
      if (!vid.paused) emit('progress', vid.currentTime)
    } else if (props.viewType === 'pop' && props.playbackSec != null) {
      syncSlave(vid, props.playbackSec, props.isPlaying, props.playbackRate ?? 1, slaveState)
    }
  }
  animationFrameId = requestAnimationFrame(stepRenderLoop)
}

function startRenderLoop() {
  if (animationFrameId === null) animationFrameId = requestAnimationFrame(stepRenderLoop)
}

function stopRenderLoop() {
  if (animationFrameId !== null) {
    cancelAnimationFrame(animationFrameId)
    animationFrameId = null
  }
}

function playVideo() {
  if (videoRef.value) {
    videoRef.value.play().catch((e) => console.warn(`[${props.title}] 播放提示:`, e))
    startRenderLoop()
  }
}

function pauseVideo() {
  if (videoRef.value) videoRef.value.pause()
}

function handleVisibilityChange() {
  if (document.visibilityState === 'visible' && props.isPlaying && videoRef.value) {
    if (videoRef.value.paused) videoRef.value.play().catch(() => {})
  }
}

defineExpose({ pauseVideo })

watch(
  () => props.playbackRate,
  (rate) => {
    if (props.viewType !== 'front') return
    if (!videoRef.value || !rate || rate <= 0) return
    videoRef.value.preservesPitch = true
    videoRef.value.playbackRate = rate
  }
)

watch(
  () => props.mediaUrl,
  () => {
    resetSlaveSync(slaveState)
    startedOnce = false
    if (videoRef.value) videoRef.value.currentTime = 0
  }
)

watch(
  () => props.isPlaying,
  async (playing) => {
    await nextTick()
    if (!videoRef.value) return
    if (playing) playVideo()
    else {
      pauseVideo()
      stopRenderLoop()
    }
  },
  { immediate: true }
)

onMounted(() => {
  document.addEventListener('visibilitychange', handleVisibilityChange)
})

onBeforeUnmount(() => {
  stopRenderLoop()
  document.removeEventListener('visibilitychange', handleVisibilityChange)
})
</script>

<template>
  <div class="panel" style="flex: 1">
    <div class="panel-title">{{ title }}</div>
    <div class="panel-body" style="padding: 0; flex: 1; position: relative">
      <video
        ref="videoRef"
        class="stream-video"
        :src="mediaUrl"
        :muted="isMuted"
        playsinline
        preload="auto"
        @ended="emit('ended')"
      ></video>
    </div>
  </div>
</template>
