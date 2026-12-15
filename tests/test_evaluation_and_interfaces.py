"""评估解析、数据提取与接口层（interfaces）单元测试."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.helpers import (
    AsyncLoopRunner,
    FakeEventBus,
    FakeRedis,
    FakeWebSocket,
    ensure_fastapi_stub,
    ensure_redis_stub,
)


class TestQwenEvaluatorLogic(unittest.TestCase):
    """QwenEvaluator Prompt 构建与评分提取单元测试."""

    def setUp(self) -> None:
        from evaluation.qwen_evaluator import QwenEvaluator

        self.evaluator = QwenEvaluator(model_path="models/evaluation/Qwen3-8B")

    def test_extract_score_strips_think_and_supports_fallbacks(self) -> None:
        """_extract_score 剔除 <think> 干扰后准确提取总分及兜底默认分."""
        text_with_think = "<think>先假设总分：1分/10分，逐步复核后发现合规。</think>\n#### 总分: 9分/10分"
        self.assertEqual(self.evaluator._extract_score(text_with_think), 9)
        self.assertEqual(self.evaluator._extract_score("得分: 8"), 8)
        self.assertEqual(self.evaluator._extract_score("综合成绩 7/10"), 7)
        self.assertEqual(self.evaluator._extract_score("评分：6"), 6)
        self.assertEqual(self.evaluator._extract_score("未给出明确数字"), 5)

    def test_build_prompt_supports_all_flow_types(self) -> None:
        """四种核电流程均产出含规则约束与思考指令的完整 Prompt."""
        cases = [
            (
                "supervision",
                "监护制",
                {"content_checklist": {"request": True, "bound": True}},
            ),
            ("self_ticket", "自唱票", {"device_code": "1EAS001PO"}),
            ("info_notice", "信息通报", {"content_checklist": {"shout_finished": True}}),
            ("normal_comm", "普通沟通", {}),
        ]
        for flow_type, expected_label, extra in cases:
            payload = {
                "flow_id": 2,
                "flow_type": flow_type,
                "flow_start_sec": 10.0,
                "flow_end_sec": 25.0,
                "flow_continue_sec": 15.0,
                "voice_events": [{"localSec": 11.0, "key_moment": "确认"}],
                "tracker_events": [],
                "gaze_events": [],
                "behavior_events": [],
                **extra,
            }
            prompt = self.evaluator._build_prompt(payload, total_flows=3)
            self.assertIn(expected_label, prompt)
            self.assertIn("第 2 个", prompt)
            self.assertIn("<think>", prompt)
            if flow_type == "self_ticket":
                self.assertIn("1EAS001PO", prompt)

        unknown = self.evaluator._build_prompt({"flow_type": "custom_flow"})
        self.assertEqual(unknown, "评估流程类型: custom_flow")


class TestFlowDataExtractorLogic(unittest.TestCase):
    """FlowDataExtractor 进度过滤与 JSON 时间窗抽取单元测试."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        from evaluation.flow_data_extractor import FlowDataExtractor

        cls.FlowDataExtractor = FlowDataExtractor

    def test_extract_events_time_window_and_corrupt_tolerance(self) -> None:
        """闭区间精确截取 [start_sec, end_sec] 并容忍缺失或损坏 JSON."""
        with tempfile.TemporaryDirectory() as temp_dir:
            voice_dir = os.path.join(temp_dir, "voice")
            gaze_dir = os.path.join(temp_dir, "gaze")
            os.makedirs(voice_dir, exist_ok=True)
            os.makedirs(gaze_dir, exist_ok=True)

            with open(
                os.path.join(voice_dir, "voice_key_moments.json"),
                "w",
                encoding="utf-8",
            ) as file_obj:
                json.dump(
                    [
                        {"localSec": 9.9, "key_moment": "窗前"},
                        {"localSec": 10.0, "key_moment": "起点边界"},
                        {"localSec": 15.0, "key_moment": "窗内"},
                        {"localSec": 20.0, "key_moment": "终点边界"},
                        {"localSec": 20.1, "key_moment": "窗后"},
                    ],
                    file_obj,
                    ensure_ascii=False,
                )

            with open(
                os.path.join(gaze_dir, "gaze_key_moments.json"),
                "w",
                encoding="utf-8",
            ) as file_obj:
                file_obj.write("{broken json")

            extractor = self.FlowDataExtractor(temp_dir, redis_client=FakeRedis())
            voice_ev, tracker_ev, gaze_ev, behavior_ev = extractor.extract(10.0, 20.0, wait=False)
            self.assertEqual(
                [item["key_moment"] for item in voice_ev],
                ["起点边界", "窗内", "终点边界"],
            )
            self.assertEqual(tracker_ev, [])
            self.assertEqual(gaze_ev, [])
            self.assertEqual(behavior_ev, [])

    def test_get_all_module_progress_excludes_done_and_invalid(self) -> None:
        """剔除已 source_done 的源并忽略非数值进度字段."""
        fake_redis = FakeRedis()
        fake_redis.hset("inference:progress", "tracker.tracking", "22.5")
        fake_redis.hset("inference:progress", "voice.voice", "30.0")
        fake_redis.hset("inference:progress", "bad.field", "not_a_float")
        fake_redis.hset("inference:source_done", "voice.voice", "30.0")

        with tempfile.TemporaryDirectory() as temp_dir:
            extractor = self.FlowDataExtractor(temp_dir, redis_client=fake_redis)
            progress = extractor._get_all_module_progress()
            self.assertEqual(progress, {"tracker.tracking": 22.5})

    def test_extract_aborts_immediately_when_cancel_event_is_set(self) -> None:
        """cancel_event 置位时立即中止等待并返回空四元组."""
        fake_redis = FakeRedis()
        fake_redis.hset("inference:progress", "tracker.tracking", "1.0")
        cancel_event = threading.Event()
        cancel_event.set()

        with tempfile.TemporaryDirectory() as temp_dir:
            extractor = self.FlowDataExtractor(temp_dir, redis_client=fake_redis)
            started_at = time.monotonic()
            voice_ev, tracker_ev, gaze_ev, behavior_ev = extractor.extract(
                10.0,
                20.0,
                wait=True,
                timeout=30,
                cancel_event=cancel_event,
            )
            elapsed_sec = time.monotonic() - started_at

            self.assertLess(elapsed_sec, 0.5)
            self.assertEqual((voice_ev, tracker_ev, gaze_ev, behavior_ev), ([], [], [], []))


class TestFlowEvaluationManagerLogic(unittest.TestCase):
    """FlowEvaluationManager Redis 连接透传与取消生命周期单测."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        from evaluation.flow_evaluation_manager import FlowEvaluationManager
        from runtime.event_bus import EventTopic

        cls.FlowEvaluationManager = FlowEvaluationManager
        cls.EventTopic = EventTopic

    def test_manager_forwards_custom_redis_connection_params(self) -> None:
        """初始化时将指定 redis_host/redis_port/redis_db 透传给进度查询客户端."""
        bus = FakeEventBus()
        fake_redis = FakeRedis(decode_responses=True)

        with tempfile.TemporaryDirectory() as temp_dir, patch("redis.Redis", return_value=fake_redis) as redis_ctor:
            self.FlowEvaluationManager(
                event_bus_middleware=bus,
                result_dir=temp_dir,
                redis_host="10.0.0.2",
                redis_port=6380,
                redis_db=13,
            )

        redis_ctor.assert_called_once_with(host="10.0.0.2", port=6380, db=13, decode_responses=True)

    def test_reset_cancels_in_flight_evaluation_without_invoking_qwen(self) -> None:
        """reset 置位取消事件后, 在途提取任务在清库后立即退出且不触发 Qwen."""
        bus = FakeEventBus()
        fake_redis = FakeRedis(decode_responses=True)
        fake_redis.hset("inference:progress", "behavior.video_pop", "5.0")
        eval_calls: list[dict[str, object]] = []

        with tempfile.TemporaryDirectory() as temp_dir:
            manager = self.FlowEvaluationManager(
                event_bus_middleware=bus,
                result_dir=temp_dir,
                redis_client=fake_redis,
            )
            manager._qwen_evaluator.evaluate = lambda flow_payload, stream_callback=None, total_flows=0: (
                eval_calls.append(flow_payload) or {}
            )

            bus.publish(
                self.EventTopic.FLOW_ENDED,
                {
                    "flow_id": 1,
                    "flow_type": "normal_comm",
                    "flow_start_sec": 20.0,
                    "flow_end_sec": 25.0,
                },
                timestamp=25.0,
            )
            time.sleep(0.1)

            manager.reset()
            fake_redis.flushdb()
            manager.finalize()
            manager._executor.shutdown(wait=True)

            self.assertEqual(eval_calls, [])
            self.assertFalse(os.path.exists(os.path.join(temp_dir, "evaluation", "extracted_normal_comm_1.json")))
            self.assertFalse(os.path.exists(os.path.join(temp_dir, "qwen", "qwen_response_normal_comm_1.json")))


class TestInterfacesLayerUnit(unittest.TestCase):
    """WSHandler 与 create_app 中间件注入单元测试."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_fastapi_stub()
        from interfaces.http_server import create_app
        from interfaces.ws_handler import WSHandler

        cls.create_app = staticmethod(create_app)
        cls.WSHandler = WSHandler

    def test_build_vis_payload_and_playback_monotonicity(self) -> None:
        """验证协议头编码、播放秒数单调不回退与缓存重置契约."""
        self.assertEqual(
            self.WSHandler._build_vis_payload("front", "init", b"ABC"),
            b"\x00\x00ABC",
        )
        self.assertEqual(
            self.WSHandler._build_vis_payload("pop", "media", b"XYZ"),
            b"\x01\x01XYZ",
        )
        self.assertEqual(
            self.WSHandler._build_vis_payload("front", "end", b""),
            b"\x00\x02",
        )
        self.assertEqual(
            self.WSHandler._build_vis_payload("pop", "unknown", b"1"),
            b"\x01\x011",
        )

        handler = self.WSHandler()
        handler.update_playback_sec(12.5)
        handler.update_playback_sec(8.0)
        self.assertEqual(handler.get_playback_sec(), 12.5)

        handler.send_vis_chunk("front", "init", b"ftypmoov")
        self.assertIn("front", handler._vis_init_cache)
        handler.reset()
        self.assertEqual(handler.get_playback_sec(), 0.0)
        self.assertEqual(handler._vis_init_cache, {})

    def test_connect_snapshot_handles_edge_global_sec_and_disconnect(self) -> None:
        """状态快照在 inf/nan/负值 时安全回落 0.0，断开正确清理连接数."""
        with AsyncLoopRunner() as runner:
            handler = self.WSHandler()
            handler.set_event_loop(runner.loop)
            pipeline_state = {"status": "running"}

            for bad_val, expected_sec in (
                (14.5, 14.5),
                (float("inf"), 0.0),
                (float("nan"), 0.0),
                (-3.0, 0.0),
            ):
                fake_sync_middleware = SimpleNamespace(_compute_global_sec=lambda val=bad_val: val)
                handler.set_state_refs(120.0, pipeline_state, fake_sync_middleware)
                ws = FakeWebSocket()
                runner.run(handler.connect(ws))
                self.assertTrue(ws.accepted)
                self.assertEqual(handler.get_client_count(), 1)
                snapshot = json.loads(ws.sent_texts[-1])
                self.assertEqual(snapshot["source"], "status")
                self.assertEqual(snapshot["totalDuration"], 120.0)
                self.assertEqual(snapshot["globalSec"], expected_sec)
                self.assertEqual(snapshot["status"], "running")
                handler.disconnect(ws)
                self.assertEqual(handler.get_client_count(), 0)

    def test_create_app_wires_middleware_state(self) -> None:
        """create_app 接收 event_bus_middleware 与 inference_sync_middleware 并挂载状态."""
        fake_bus_middleware = FakeEventBus()
        fake_sync_middleware = SimpleNamespace(reset=lambda: None)
        fake_paths = SimpleNamespace(base_dir="/tmp")
        app = self.create_app(
            config={"duration": 60.0},
            event_bus_middleware=fake_bus_middleware,
            paths=fake_paths,
            inference_sync_middleware=fake_sync_middleware,
        )
        self.assertIs(app.state.inference_sync_middleware, fake_sync_middleware)
        self.assertEqual(app.state.pipeline_state, {"status": "idle"})
        self.assertIsInstance(app.state.ws_handler, self.WSHandler)


if __name__ == "__main__":
    unittest.main()
