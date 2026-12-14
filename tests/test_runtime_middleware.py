"""运行时中间件层（runtime）单元测试."""

from __future__ import annotations

import io
import json
import struct
import threading
import unittest
from unittest.mock import patch

from runtime.inference_stream import InferenceStreamMiddleware, _fine_source, _progress_field
from runtime.vis_encoder import VisEncoderMiddleware, _read_box
from tests.helpers import FakeRedis, ensure_redis_stub


def _make_box(box_type: bytes, body: bytes) -> bytes:
    """构造标准 ISO BMFF box 字节流."""
    total_size = 8 + len(body)
    return struct.pack(">I", total_size) + box_type + body


class TestInferenceStreamAndVisEncoderMiddleware(unittest.TestCase):
    """InferenceStreamMiddleware 与 VisEncoderMiddleware 测试."""

    def test_progress_field_mapping(self) -> None:
        """大类.细粒度映射与逆解析."""
        self.assertEqual(_progress_field("tracking"), "tracker.tracking")
        self.assertEqual(_progress_field("custom"), "custom.custom")
        self.assertEqual(_fine_source("tracker.tracking"), "tracking")
        self.assertEqual(_fine_source("voice"), "voice")

    def test_inference_stream_middleware_with_fake_redis(self) -> None:
        """InferenceStreamMiddleware 进度、事件推送与完成标记."""
        ensure_redis_stub()
        import infra.redis_conn

        fake_redis = FakeRedis()
        with patch.object(infra.redis_conn, "get_redis_client", return_value=fake_redis):
            stream_middleware = InferenceStreamMiddleware(fps=30.0)
            stream_middleware.update_module_time("tracking", 12.5)
            self.assertEqual(fake_redis.hashes["inference:progress"]["tracker.tracking"], "12.5")
            stream_middleware.update_module_snapshot("tracker", {"count": 2})
            stream_middleware.push_display("progress", {"localSec": 12.5, "data": {"pct": 50.0}})
            stream_middleware.push_display("tracking", {"data": "missing_sec"})
            self.assertEqual(fake_redis.xlen("inference:results:all"), 1)
            stream_middleware.push_display("tracking", {"localSec": 12.5, "boxes": []})
            self.assertEqual(fake_redis.xlen("inference:results:all"), 2)
            stream_middleware.mark_owned_done({"tracking", "video_front"}, default_sec=0.0)
            self.assertEqual(fake_redis.hashes["inference:source_done"]["tracker.tracking"], "12.5")
            self.assertEqual(fake_redis.hashes["inference:source_done"]["tracker.video_front"], "0.0")

    def test_read_box_standard_extended_and_eof(self) -> None:
        """_read_box 支持标准盒、64 位扩展长度、EOF 盒及截断头容错."""
        b1 = _make_box(b"ftyp", b"isom")
        ext_body = b"123456"
        b2 = struct.pack(">I", 1) + b"moof" + struct.pack(">Q", 16 + len(ext_body)) + ext_body
        b3 = struct.pack(">I", 0) + b"mdat" + b"taildata"
        buf = io.BytesIO(b1 + b2 + b3)

        self.assertEqual(_read_box(buf), (b1, b"ftyp"))
        self.assertEqual(_read_box(buf), (b2, b"moof"))
        self.assertEqual(_read_box(buf), (b3, b"mdat"))
        self.assertIsNone(_read_box(buf))
        self.assertIsNone(_read_box(io.BytesIO(b"\x00\x00\x00")))

    def test_runtime_lazy_exports(self) -> None:
        """runtime 延迟导出完整中间件符号清单."""
        import runtime

        self.assertIn("EventBusMiddleware", runtime.__all__)
        self.assertIn("InferenceStreamMiddleware", runtime.__all__)
        self.assertIn("InferenceSyncMiddleware", runtime.__all__)
        self.assertIn("VisEncoderMiddleware", runtime.__all__)
        self.assertIs(runtime.VisEncoderMiddleware, VisEncoderMiddleware)
        with self.assertRaises(AttributeError):
            _ = runtime.NoSuchMiddlewareXYZ


class TestInferenceSyncMiddlewareLogic(unittest.TestCase):
    """InferenceSyncMiddleware 核心对齐水位、pending 排序、坏 JSON 清理与游标推进单元测试."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        from runtime.inference_sync import InferenceSyncMiddleware

        cls.InferenceSyncMiddleware = InferenceSyncMiddleware

    def test_compute_global_sec_filtering_rules(self) -> None:
        """global_sec 仅取 expected 且未结束、未近片尾 source 的最小进度."""
        import infra.redis_conn

        fake_redis = FakeRedis()
        with patch.object(infra.redis_conn, "get_redis_client", return_value=fake_redis):
            sync_middleware = self.InferenceSyncMiddleware(
                expected_sources={"voice", "tracking", "gaze"},
                total_sec=100.0,
            )
            fake_redis.hset("inference:progress", "tracker.tracking", "20.0")
            fake_redis.hset("inference:progress", "tracker.gaze", "99.0")
            fake_redis.hset("inference:progress", "voice.voice", "50.0")
            fake_redis.hset("inference:progress", "behavior.video_pop", "5.0")
            fake_redis.hset("inference:source_done", "voice.voice", "50.0")

            self.assertEqual(sync_middleware._compute_global_sec(), 20.0)

            fake_redis.hset("inference:source_done", "tracker.tracking", "20.0")
            self.assertEqual(sync_middleware._compute_global_sec(), float("inf"))

    def test_classify_parse_and_stream_cursor_advancement(self) -> None:
        """乱序事件按 local_sec 排序分割，坏 JSON 被标记删除且游标不回读."""
        import infra.redis_conn

        fake_redis = FakeRedis()
        with patch.object(infra.redis_conn, "get_redis_client", return_value=fake_redis):
            sync_middleware = self.InferenceSyncMiddleware(expected_sources={"voice"})
            fake_redis.xadd(
                "inference:results:all",
                {
                    "local_sec": "15.0",
                    "payload": json.dumps({"source": "voice", "localSec": 15.0}),
                },
            )
            fake_redis.xadd(
                "inference:results:all",
                {
                    "local_sec": "5.0",
                    "payload": json.dumps({"source": "voice", "localSec": 5.0}),
                },
            )
            fake_redis.xadd(
                "inference:results:all",
                {"local_sec": "7.0", "payload": "{corrupt-json"},
            )

            entries = sync_middleware._read_stream_entries(count=10)
            self.assertEqual(len(entries), 3)
            sync_middleware._last_stream_id = entries[-1][0]
            self.assertEqual(sync_middleware._read_stream_entries(count=10), [])


class TestEventBusMiddlewareUnit(unittest.TestCase):
    """EventBusMiddleware 发布/订阅分发与容错行为单元测试."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        from runtime.event_bus import EventBusMiddleware, EventTopic

        cls.EventBusMiddleware = EventBusMiddleware
        cls.EventTopic = EventTopic

    def test_publish_subscribe_fanout_and_error_isolation(self) -> None:
        """发布事件经消费组投递给多订阅者，异常与坏 JSON 均不阻塞后续消息."""
        import infra.redis_conn

        fake_redis = FakeRedis(decode_responses=True)
        with patch.object(infra.redis_conn, "get_redis_client", return_value=fake_redis):
            event_bus_middleware = self.EventBusMiddleware(consumer_name="unit_bus")
            received: list[dict] = []
            done_event = threading.Event()

            def _bad_handler(event: dict) -> None:
                del event
                raise RuntimeError("subscriber failure")

            def _good_handler(event: dict) -> None:
                received.append(event)
                if len(received) >= 2:
                    done_event.set()

            event_bus_middleware.subscribe(self.EventTopic.VOICE_KEY_MOMENT, _bad_handler)
            event_bus_middleware.subscribe(self.EventTopic.VOICE_KEY_MOMENT, _good_handler)

            stream_key = event_bus_middleware._get_stream_key(self.EventTopic.VOICE_KEY_MOMENT)
            event_bus_middleware._ensure_consumer_group(stream_key)

            event_bus_middleware.start()
            try:
                fake_redis.xadd(stream_key, {"payload": "{not-json"})
                event_bus_middleware.publish(
                    self.EventTopic.VOICE_KEY_MOMENT,
                    {"key_moment": "请求监护"},
                    timestamp=5.0,
                )
                event_bus_middleware.publish(
                    self.EventTopic.VOICE_KEY_MOMENT,
                    {"key_moment": "收到"},
                    timestamp=8.0,
                )
                self.assertTrue(done_event.wait(timeout=3.0))
            finally:
                event_bus_middleware.stop()

            self.assertEqual(
                [item["data"]["key_moment"] for item in received],
                ["请求监护", "收到"],
            )
            self.assertGreaterEqual(
                len(fake_redis._acked[(stream_key, "unit_bus_group")]),
                3,
            )


if __name__ == "__main__":
    unittest.main()
