# 流式语音识别与成句（`perception/voice`）

## 定位与职责边界

`perception/voice/` 负责 `camFRONT` 音轨（或实时直播音频流）的增量拉流、在线切片、Qwen3-ASR 流式转写与 ForcedAligner 字级时间对齐、核电岗位词/九字设备码纠错，以及跨段成句后的关键词时序发布。本模块**不执行**音视频渲染或规程状态机转移。

## 目录

```text
perception/voice/
├── __init__.py            # 延迟导出 VoiceModule / SpeechTranscriber / VoiceStorage
├── voice_module.py        # VoiceModule：串联流式采集、SentenceAssembler 与字幕/事件推送
├── streaming_source.py    # PcmStream / PcmRing / is_live_source：ffmpeg PCM 管道与有界环形缓冲
├── segmenters.py          # BaseSegmenter / SilenceVadSegmenter / FixedWindowSegmenter 与工厂函数
├── speech_transcriber.py  # SpeechTranscriber、文本/设备码归一化、拼音模糊匹配与关键词提取
├── sentence_assembler.py  # SentenceAssembler：边界重叠去重、保护词防切分与停顿封句
└── storage_voice.py       # VoiceStorage：输出 voice_key_moments.json 与 voice_full_text.json
```

## 核心处理链路、配置与产物

`PcmStream`（`stream_block_sec` 块读入，约 `38.6s` 有界 `PcmRing`）→ `build_segmenter(config.voice.segmenter)`（`silence_vad` 能量低点防切词 / `fixed_window`）→ `SpeechTranscriber`（带 `boundary_overlap_sec` 左上下文）→ `SentenceAssembler`（`sentence_gap_sec`、`protected_words`、`protected_hold_sec`、`max_sentence_sec`）→ `process_transcribed_words()`。

- **配置段**（[config.yaml](../../config.yaml) `voice.*`）：`model_path`、`aligner_path`、`sample_rate`、`vad_*`、`segmenter`、`boundary_overlap_sec`、`sentence_gap_sec`、`protected_*`、`fixed_window_*`。
- **发布事件**：`VOICE_KEY_MOMENT`（含 `localSec`、`key_moment`、`keys`）与字幕文本流 `voice`。
- **落盘产物**：`{result_dir}/voice/voice_key_moments.json` 与 `voice_full_text.json`。

## 生产运维与时序不变量

- **参数约束**：生产调参时必须保持 `voice.sentence_gap_sec ≥ voice.vad_min_silence_sec`（默认 `1.0 ≥ 0.8`），否则岗位词可能被句边界切开；`protected_words` 默认 `null` 自动派生关键词保护表。
- **两项核心不变量**：流式进度必须按已解码段结束时间上报（禁止用音频读取游标）；`process_transcribed_words()` 必须严格按关键词在句中的实际出现位置排序输出，保证下游 `NormalCommRule` 词序判定不失效。

## 本地验证

```bash
python3 -m unittest tests/test_voice_pipeline.py -v
```
