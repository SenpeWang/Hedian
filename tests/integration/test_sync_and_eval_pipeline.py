"""InferenceStreamMiddleware -> InferenceSyncMiddleware 全局对齐 -> FlowDataExtractor 证据抽取端到端集成测试."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from infra.path_manager import PathConfig
from tests.helpers import FakeEventBus, FakeRedis, ensure_redis_stub


class TestSyncAndEvalPipelineIntegration(unittest.TestCase):
    """验证 InferenceStreamMiddleware、InferenceSyncMiddleware 全局时钟推送与四模态 FlowDataExtractor 协同."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        from evaluation.flow_data_extractor import FlowDataExtractor
        from perception.behavior.storage_behavior import BehaviorStorage
        from perception.gaze.storage_gaze import GazeStorage
        from perception.voice.storage_voice import VoiceStorage
        from rules.normal_comm_rule import NormalCommRule
        from runtime.event_bus import EventTopic
        from runtime.inference_stream import InferenceStreamMiddleware
        from runtime.inference_sync import InferenceSyncMiddleware

        cls.EventTopic = EventTopic
        cls.InferenceStreamMiddleware = InferenceStreamMiddleware
        cls.InferenceSyncMiddleware = InferenceSyncMiddleware
        cls.FlowDataExtractor = FlowDataExtractor
        cls.BehaviorStorage = BehaviorStorage
        cls.GazeStorage = GazeStorage
        cls.VoiceStorage = VoiceStorage
        cls.NormalCommRule = NormalCommRule

    def test_stream_sync_global_clock_flow_forwarding_and_done(self) -> None:
        """多源进度受最慢源约束推进, 规程事件自动合批转发并在全部完成后推哨兵."""
        fake_redis = FakeRedis()
        bus = FakeEventBus()

        with patch("infra.redis_conn.get_redis_client", return_value=fake_redis):
            sync_middleware = self.InferenceSyncMiddleware(
                fps=30.0,
                expected_sources={"tracking", "voice", "video_pop"},
                total_sec=100.0,
                event_bus_middleware=bus,
            )
            rule = self.NormalCommRule()
            rule.subscribe_events(bus)
            self.addCleanup(rule.reset)

            batches = []
            sync_middleware.set_push_callback(batches.append)

            stream_middleware = self.InferenceStreamMiddleware(fps=30.0)
            stream_middleware.update_module_time("voice", 30.0)
            stream_middleware.push_display(
                "voice",
                {"localSec": 25.0, "tag": "text", "data": {"text": "未来字幕", "keys": []}},
            )

            stream_middleware.update_module_time("tracking", 12.0)
            stream_middleware.update_module_time("video_pop", 12.0)

            bus.publish(
                self.EventTopic.VOICE_KEY_MOMENT,
                {"localSec": 10.0, "key_moment": "一回路"},
                timestamp=10.0,
            )
            bus.publish(
                self.EventTopic.VOICE_KEY_MOMENT,
                {"localSec": 11.0, "key_moment": "请讲"},
                timestamp=11.0,
            )

            sync_middleware._try_finish_or_push(sync_middleware._compute_global_sec())
            self.assertEqual(len(batches), 1)
            first_batch = batches[0]
            self.assertEqual(first_batch["globalSec"], 12.0)
            self.assertIn("flow_start", first_batch)
            self.assertNotIn("voice", first_batch)
            self.assertEqual(first_batch["sourceTimes"]["front"], 12.0)
            self.assertEqual(first_batch["sourceTimes"]["pop"], 12.0)
            self.assertEqual(first_batch["sourceTimes"]["voice"], 30.0)

            bus.publish(
                self.EventTopic.VOICE_KEY_MOMENT,
                {"localSec": 26.0, "key_moment": "收到"},
                timestamp=26.0,
            )
            stream_middleware.mark_owned_done({"tracking"}, default_sec=30.0)
            stream_middleware.update_module_time("video_pop", 28.0)

            sync_middleware._try_finish_or_push(sync_middleware._compute_global_sec())
            self.assertEqual(len(batches), 2)
            second_batch = batches[1]
            self.assertEqual(second_batch["globalSec"], 28.0)
            self.assertEqual(second_batch["voice"][0]["data"]["text"], "未来字幕")
            self.assertEqual(second_batch["flow_end"][0]["data"]["flow_id"], 1)

            stream_middleware.mark_owned_done({"video_pop", "voice"}, default_sec=30.0)
            sync_middleware._try_finish_or_push(sync_middleware._compute_global_sec())
            self.assertIsNone(batches[-1])

    def test_storage_artifacts_extracted_by_flow_data_extractor(self) -> None:
        """各模块 Storage 原子落盘产物与 FakeRedis 进度协同 FlowDataExtractor 精确抽取时间窗."""
        fake_redis = FakeRedis()

        with tempfile.TemporaryDirectory() as tmp:
            paths = PathConfig.from_config({"paths": {"result_root": tmp}}, base_dir=tmp)
            result_dir = str(paths.get_result_dir("run_eval"))

            voice_storage = self.VoiceStorage(paths)
            voice_storage.save_results(
                "run_eval",
                [
                    {"localSec": 5.0, "text": "窗口外语音", "key_moment": "一回路"},
                    {"localSec": 12.0, "text": "窗口内请求监护", "key_moment": "请求监护"},
                ],
            )
            gaze_storage = self.GazeStorage(paths)
            gaze_storage.save_key_moments(
                "run_eval",
                [
                    {"localSec": 13.0, "key_moment": "IN_ROI"},
                    {"localSec": 40.0, "key_moment": "ALERT"},
                ],
            )
            behavior_storage = self.BehaviorStorage(paths)
            behavior_storage.add_event(
                "run_eval",
                {"localSec": 15.0, "key_moment": "ROAD1手指屏幕", "source": "behavior"},
            )

            with patch("infra.redis_conn.get_redis_client", return_value=fake_redis):
                stream_middleware = self.InferenceStreamMiddleware(fps=30.0)
                for src in ("voice", "tracking", "gaze", "video_pop"):
                    stream_middleware.update_module_time(src, 25.0)

            extractor = self.FlowDataExtractor(result_dir, redis_client=fake_redis)
            extractor._enabled_modules = {"voice", "tracker", "gaze", "behavior"}

            with patch("evaluation.flow_data_extractor.time.sleep", return_value=None):
                voice_evs, tracker_evs, gaze_evs, behavior_evs = extractor.extract(10.0, 20.0, wait=True, timeout=5)

            self.assertEqual([ev["localSec"] for ev in voice_evs], [12.0])
            self.assertEqual(tracker_evs, [])
            self.assertEqual([ev["localSec"] for ev in gaze_evs], [13.0])
            self.assertEqual([ev["localSec"] for ev in behavior_evs], [15.0])

            extractor.save_extracted_data(
                {
                    "flow_id": 7,
                    "flow_type": "supervision",
                    "voice": voice_evs,
                    "gaze": gaze_evs,
                    "behavior": behavior_evs,
                }
            )
            saved_file = os.path.join(result_dir, "evaluation", "extracted_supervision_7.json")
            self.assertTrue(os.path.isfile(saved_file))
            with open(saved_file, encoding="utf-8") as file_obj:
                loaded = json.load(file_obj)
            self.assertEqual(loaded["flow_id"], 7)
