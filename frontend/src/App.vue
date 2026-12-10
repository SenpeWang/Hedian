<script setup lang="ts">
import { ref, onMounted, onErrorCaptured } from 'vue'
import { usePlayback } from './composables/usePlayback'
import { useTranscript } from './composables/useTranscript'
import { useNotify } from './composables/useNotify'
import { useReports } from './composables/useReports'
import { resetPipeline } from './api/pipeline'
import { createLogger } from './media/logger'
import HeaderBar from './components/HeaderBar.vue'
import VideoPanel from './components/VideoPanel.vue'
import VoicePanel from './components/VoicePanel.vue'
import NotifyPanel from './components/NotifyPanel.vue'
import ReportPanel from './components/ReportPanel.vue'

const log = createLogger('app')

const currentPlaybackSec = ref(0)

const playback = usePlayback(currentPlaybackSec)
const transcript = useTranscript(playback.currentPlaybackSec)
const notify = useNotify(playback.currentPlaybackSec)
const reports = useReports()

function handleBatch(raw: Record<string, unknown>): void {
  const d = (raw.meta || raw) as Record<string, unknown>
  if (Array.isArray(d.flow_start)) for (const fe of d.flow_start) notify.addFlow(fe, true)
  if (Array.isArray(d.flow_end)) for (const fe of d.flow_end) notify.addFlow(fe, false)
  if (Array.isArray(d.voice)) for (const v of d.voice) transcript.addVoice(v)
  if (Array.isArray(d.tracking)) for (const t of d.tracking) notify.addTracking(t)
  if (Array.isArray(d.gaze)) notify.addGaze(d.gaze)
  if (Array.isArray(d.behavior)) for (const b of d.behavior) notify.addBehavior(b)
}

playback.onBatch(handleBatch)
playback.onReport(reports.handleReportEvent)

function resetAll(): void {
  playback.resetState()
  transcript.reset()
  notify.reset()
  reports.reset()
}

const frontPanelRef = ref<InstanceType<typeof VideoPanel> | null>(null)
const popPanelRef = ref<InstanceType<typeof VideoPanel> | null>(null)

onMounted(() => {
  resetPipeline()
    .catch(() => {})
    .finally(resetAll)
})

function handleStart() {
  resetAll()
  playback.startPipeline()
}

function handleStop() {
  frontPanelRef.value?.pauseVideo()
  popPanelRef.value?.pauseVideo()
  playback.stopPipeline()
}

function handleFrontProgress(sec: number) {
  playback.reportPlaybackProgress(sec)
}

function handleFrontEnded() {
  popPanelRef.value?.pauseVideo()
}

onErrorCaptured((err, _instance, info) => {
  log.error(`组件异常(${info})`, err)
  return false
})

const ws = {
  status: playback.status,
  progress: playback.progress,
  isPlaying: playback.isPlaying,
  fmt: playback.fmt,
  frontMediaUrl: playback.frontMediaUrl,
  popMediaUrl: playback.popMediaUrl,
  playbackRate: playback.playbackRate,
  currentPlaybackSec: playback.currentPlaybackSec,
  voiceEntries: transcript.voiceEntries,
  people: notify.people,
  gaze: notify.gaze,
  notifyEvents: notify.notifyEvents,
  segCards: reports.segCards,
  supN: reports.supN,
  ticketN: reports.ticketN,
  noticeN: reports.noticeN,
  commN: reports.commN,
  totalScore: reports.totalScore,
  avgScore: reports.avgScore,
  toggleCard: reports.toggleCard,
  resetState: resetAll
}
</script>

<template>
  <HeaderBar
    :status="ws.status.value"
    :progress="ws.progress.value"
    @start="handleStart"
    @stop="handleStop"
  />

  <div class="main">
    <div class="video-col">
      <VideoPanel
        ref="frontPanelRef"
        title="camFRONT"
        :media-url="ws.frontMediaUrl.value"
        :is-muted="false"
        view-type="front"
        :is-playing="ws.isPlaying.value"
        :playback-rate="ws.playbackRate.value"
        @progress="handleFrontProgress"
        @ended="handleFrontEnded"
      />
    </div>
    <div class="video-col">
      <VideoPanel
        ref="popPanelRef"
        title="camPOP"
        :media-url="ws.popMediaUrl.value"
        :is-muted="true"
        view-type="pop"
        :is-playing="ws.isPlaying.value"
        :playback-rate="ws.playbackRate.value"
        :playback-sec="ws.currentPlaybackSec.value"
      />
    </div>
  </div>

  <div class="bottom">
    <VoicePanel :entries="ws.voiceEntries.value" :fmt="ws.fmt" />
    <NotifyPanel
      :people="ws.people.value"
      :gaze="ws.gaze.value"
      :events="ws.notifyEvents.value"
      :fmt="ws.fmt"
    />
    <ReportPanel
      :seg-cards="ws.segCards.value"
      :sup-n="ws.supN.value"
      :ticket-n="ws.ticketN.value"
      :notice-n="ws.noticeN.value"
      :comm-n="ws.commN.value"
      :total="ws.totalScore.value"
      :avg="ws.avgScore.value"
      @toggle="ws.toggleCard"
    />
  </div>
</template>
