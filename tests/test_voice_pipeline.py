"""语音分片策略与句子组装器单元测试."""

from __future__ import annotations

import unittest

import numpy as np

from modules.voice.segmenters import (
    FixedWindowSegmenter,
    SilenceVadSegmenter,
    build_segmenter,
)
from modules.voice.sentence_assembler import (
    SentenceAssembler,
    resolve_protected_words,
    tail_breaks_protected_word,
    tail_is_protected_prefix,
)
from modules.voice.speech_transcriber import (
    apply_corrections,
    normalize_devices_in_text,
    normalize_qwen_results,
    normalize_spoken_text,
    process_transcribed_words,
)
from modules.voice.streaming_source import PcmRing, is_live_source


class TestSentenceAssembler(unittest.TestCase):
    """SentenceAssembler 词去重、保护词与封句测试."""

    def test_protected_word_helpers(self) -> None:
        """保护词解析、前缀检测与跨段切词检测."""
        words = resolve_protected_words(["一回路", "二回路", "请"])
        self.assertEqual(words, ("一回路", "二回路"))
        self.assertEqual(resolve_protected_words([]), ())
        self.assertTrue(tail_is_protected_prefix("请帮我看看一回", ["一回路"]))
        self.assertFalse(tail_is_protected_prefix("一回路", ["一回路"]))
        self.assertTrue(tail_breaks_protected_word("请帮我看看一回", "路", ["一回路"]))
        self.assertFalse(tail_breaks_protected_word("一回路", "请讲", ["一回路"]))

    def test_assembler_dedup_gap_and_hold_timeout(self) -> None:
        """边界重叠去重、保护词挂起超时释放与强制 flush."""
        asm = SentenceAssembler(
            sentence_gap_sec=1.0,
            max_sentence_sec=30.0,
            protected_words=["一回路", "请讲"],
            protected_hold_sec=2.0,
        )
        out = asm.push(
            [
                {"word": "一回", "start": 0.0, "end": 0.4},
                {"word": "路", "start": 0.4, "end": 0.8},
            ]
        )
        self.assertEqual(out, [])

        out = asm.push(
            [
                {"word": "路", "start": 0.4, "end": 0.8},
                {"word": "请", "start": 0.85, "end": 1.1},
            ]
        )
        self.assertEqual(out, [])

        self.assertEqual(asm.tick(2.5), [])

        sealed = asm.tick(4.2)
        self.assertEqual(len(sealed), 1)
        self.assertEqual("".join(word_item["word"] for word_item in sealed[0]), "一回路请")

        asm.push([{"word": "收到", "start": 5.0, "end": 5.4}])
        flushed = asm.flush()
        self.assertEqual(len(flushed), 1)
        self.assertEqual("".join(word_item["word"] for word_item in flushed[0]), "收到")
        self.assertEqual(asm.describe()["sealed_sentences"], 2)


class TestSegmenters(unittest.TestCase):
    """音频切片器（SilenceVadSegmenter / FixedWindowSegmenter）测试."""

    def test_factory_and_unknown_name(self) -> None:
        """build_segmenter 支持两种策略并在未知策略名时报错."""
        self.assertIsInstance(build_segmenter("silence_vad"), SilenceVadSegmenter)
        self.assertIsInstance(build_segmenter("fixed_window"), FixedWindowSegmenter)
        with self.assertRaises(ValueError):
            build_segmenter("unknown_strategy")

    def test_fixed_window_segmenter(self) -> None:
        """FixedWindowSegmenter 按窗长切分、保留重叠并与 flush 衔接."""
        seg = FixedWindowSegmenter(sample_rate=100, window_sec=2.0, overlap_sec=0.5)
        chunk1 = np.ones(250, dtype=np.float32) * 0.1
        out1 = seg.push(chunk1)
        self.assertEqual(len(out1), 1)
        self.assertEqual((out1[0].start, out1[0].end), (0.0, 2.0))
        out2 = seg.flush()
        self.assertEqual(len(out2), 1)
        self.assertGreater(out2[0].end, 2.0)

    def test_silence_vad_segmenter(self) -> None:
        """SilenceVadSegmenter 在静音边界切出语音段."""
        seg = SilenceVadSegmenter(
            sample_rate=1000,
            noise_db=-35.0,
            min_silence_sec=0.4,
            speech_pad_sec=0.1,
            min_speech_sec=0.2,
            max_chunk_sec=5.0,
        )
        speech = np.full(600, 0.5, dtype=np.float32)
        silence = np.zeros(600, dtype=np.float32)
        audio = np.concatenate([silence, speech, silence])
        segments = seg.push(audio)
        segments.extend(seg.flush())
        self.assertEqual(len(segments), 1)
        self.assertLess(segments[0].start, 0.65)
        self.assertGreater(segments[0].end, 1.15)


class TestVoiceTextAndRing(unittest.TestCase):
    """文本纠错、设备码归一、词序提取不变量与 PcmRing 单元测试."""

    def test_corrections_and_device_code_normalization(self) -> None:
        """最长纠错优先、标点压缩与 5 类设备码严格长度校验."""
        corrected = apply_corrections("请调监控，合适正确，，，谢谢大家")
        self.assertEqual(corrected, "请求监护，核实正确。")

        self.assertEqual(normalize_spoken_text("EES零零幺PO"), "1EAS001PO")
        self.assertEqual(normalize_spoken_text("T1RPR零零二"), "T1RPA002")

        text_ok = normalize_devices_in_text(
            "检查1EAS零零幺PO和T1RPR零零二及LCO一.二.三"
        )
        self.assertIn("1EAS001PO", text_ok)
        self.assertIn("T1RPA002", text_ok)
        self.assertIn("LCO1.2.3", text_ok)

        invalid_len = normalize_devices_in_text("操作1EAS01泵")
        self.assertIn("1EAS01", invalid_len)

    def test_normalize_qwen_results_and_word_order_invariant(self) -> None:
        """ASR 结果归一化与 process_transcribed_words 词序及保护词不变量."""
        obj_res = type(
            "Res",
            (),
            {
                "text": "一回路请讲",
                "time_stamps": [
                    {"text": "一回路", "start_time": 1.0, "end_time": 1.4},
                    {"text": "请讲", "start_time": 1.5, "end_time": 1.9},
                ],
            },
        )()
        segs = normalize_qwen_results(obj_res, total_sec=3.0)
        self.assertEqual(len(segs), 1)
        self.assertEqual(segs[0]["start"], 1.0)
        self.assertEqual(len(segs[0]["words"]), 2)

        fallback_segs = normalize_qwen_results(
            [{"text": "纯文本段", "time_stamps": []}], total_sec=4.2
        )
        self.assertEqual((fallback_segs[0]["start"], fallback_segs[0]["end"]), (0.0, 4.2))

        reversed_order = process_transcribed_words(
            [
                {"word": "收到", "start": 1.0, "end": 1.2},
                {"word": "一回路", "start": 1.2, "end": 1.5},
                {"word": "请讲", "start": 1.5, "end": 1.8},
            ],
            sentence_gap_sec=1.0,
        )
        self.assertEqual(
            [ev["key_moment"] for ev in reversed_order],
            ["收到", "一回路", "请讲"],
        )

        protected_gap = process_transcribed_words(
            [
                {"word": "二", "start": 2.0, "end": 2.2},
                {"word": "回路", "start": 3.5, "end": 3.9},
                {"word": "请讲", "start": 4.0, "end": 4.3},
            ],
            sentence_gap_sec=1.0,
        )
        self.assertEqual(
            [ev["key_moment"] for ev in protected_gap],
            ["二回路", "请讲"],
        )

    def test_pcm_ring_slice_trim_and_live_detection(self) -> None:
        """PcmRing 跨块按绝对秒切片、超窗裁剪与流协议判定."""
        self.assertTrue(is_live_source("rtsp://192.168.1.10/live"))
        self.assertTrue(is_live_source("HTTP://example.com/audio"))
        self.assertFalse(is_live_source("/data/videos/camFRONT.mp4"))

        ring = PcmRing(retain_sec=2.0, sample_rate=10)
        for idx in range(4):
            ring.append(np.full(10, float(idx + 1), dtype=np.float32))

        self.assertAlmostEqual(ring.start_sec, 2.0)
        self.assertAlmostEqual(ring.end_sec, 4.0)
        sliced = ring.slice(1.5, 3.5)
        self.assertEqual(len(sliced), 15)
        self.assertTrue(np.allclose(sliced[:10], 3.0))
        self.assertTrue(np.allclose(sliced[10:], 4.0))
        self.assertEqual(len(ring.slice(10.0, 12.0)), 0)


if __name__ == "__main__":
    unittest.main()
