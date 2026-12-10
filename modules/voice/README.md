# 流式语音识别模块（`modules/voice`）

`modules/voice/` 负责音频流的增量采集、在线切片、Qwen3-ASR 流式转录、岗位词/设备九字码纠错以及跨段句子组装，并按词在句中的位置发布关键词事件。本模块不负责视音频叠加或规程状态转移。

## 目录

```text
modules/voice/
├── __init__.py            # 延迟导出 VoiceModule / SpeechTranscriber / VoiceStorage
├── voice_module.py        # VoiceModule：串接流式转录、SentenceAssembler 与事件/字幕推送
├── streaming_source.py    # PcmStream / PcmRing / is_live_source：ffmpeg PCM 管道与有界环形缓冲
├── segmenters.py          # BaseSegmenter / SilenceVadSegmenter / FixedWindowSegmenter 与 build_segmenter
├── speech_transcriber.py  # SpeechTranscriber、文本/数字/设备码归一化、拼音模糊匹配与关键时刻提取
├── sentence_assembler.py  # SentenceAssembler：边界重叠去重、保护词防切分与停顿封句
└── storage_voice.py       # VoiceStorage：输出 voice_key_moments.json 与 voice_full_text.json
```

## 处理链路与配置

`PcmStream`（`stream_block_sec`）-> `build_segmenter(config.voice.segmenter)`（`silence_vad` 或 `fixed_window`）-> `SpeechTranscriber`（带 `boundary_overlap_sec` 左上下文）-> `SentenceAssembler`（`sentence_gap_sec`、`protected_words`、`protected_hold_sec`、`max_sentence_sec`）-> `process_transcribed_words()`。

- **配置段**（[config.yaml](../../config.yaml) `voice.*`）：模型与对齐器路径、采样率、`vad_*`、`segmenter`、`sentence_gap_sec`、`protected_*`。
- **发布事件（`EventTopic`）**：`VOICE_KEY_MOMENT`（含 `localSec`、`key_moment`、`keys`）。
- **落盘产物**：`{result_dir}/voice/voice_key_moments.json` 与 `{result_dir}/voice/voice_full_text.json`。

## 验证

```bash
python3 -m unittest tests/test_voice_pipeline.py -v
```
