"""视觉 fMP4 切分转发、WebSocket 二进制/文本推送与状态快照集成测试."""

from __future__ import annotations

import json
import os
import struct
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core.inference_stream import InferenceStream
from core.vis_encoder import VisEncoder
from tests.helpers import (
    AsyncLoopRunner,
    FakeRedis,
    FakeWebSocket,
    ensure_fastapi_stub,
    ensure_redis_stub,
)


def _make_mp4_box(box_type: bytes, payload: bytes) -> bytes:
    """构造标准 MP4 box 字节块."""
    return struct.pack(">I", 8 + len(payload)) + box_type + payload


class TestWSPushAndVisStreamIntegration(unittest.TestCase):
    """VisEncoder -> VisStreamForwarder -> WSHandler 与 InferenceSync 推送集成测试."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        ensure_fastapi_stub()
        from core.inference_sync import InferenceSync
        from web.vis_forwarder import VisStreamForwarder
        from web.ws_handler import WSHandler

        cls.InferenceSync = InferenceSync
        cls.VisStreamForwarder = VisStreamForwarder
        cls.WSHandler = WSHandler

    def test_fmp4_file_split_forward_and_ws_binary_roundtrip(self) -> None:
        """真实 fMP4 文件经 _read_loop 切分 -> FakeRedis -> VisStreamForwarder -> WS 逐字节还原."""
        init_bytes = _make_mp4_box(b"ftyp", b"isomiso5") + _make_mp4_box(
            b"moov", b"mvhd_hdr"
        )
        media1_bytes = _make_mp4_box(b"moof", b"seq1_hdr") + _make_mp4_box(
            b"mdat", b"video_frame_01"
        )
        media2_bytes = _make_mp4_box(b"moof", b"seq2_hdr") + _make_mp4_box(
            b"mdat", b"video_frame_02"
        )
        full_mp4 = init_bytes + media1_bytes + media2_bytes

        fake_vis_redis = FakeRedis(decode_responses=False)
        with tempfile.TemporaryDirectory() as tmp:
            mp4_path = os.path.join(tmp, "sample_vis.mp4")
            with open(mp4_path, "wb") as file_obj:
                file_obj.write(full_mp4)

            with AsyncLoopRunner() as runner, patch(
                "redis.Redis", return_value=fake_vis_redis
            ):
                ws_handler = self.WSHandler()
                ws_handler.set_event_loop(runner.loop)
                client = FakeWebSocket()
                runner.run(ws_handler.connect(client))

                encoder = VisEncoder(
                    view="front",
                    video_path=None,
                    fps=30.0,
                    with_audio=False,
                )
                forwarder = self.VisStreamForwarder(ws_handler)
                forwarder.start()
                try:
                    with open(mp4_path, "rb") as stream_obj:
                        encoder._proc = SimpleNamespace(
                            stdout=stream_obj,
                            wait=lambda timeout=1: 0,
                        )
                        reader = threading.Thread(
                            target=encoder._read_loop, daemon=True
                        )
                        reader.start()
                        reader.join(timeout=3.0)

                    self.assertTrue(
                        client.wait_for(
                            lambda: len(client.sent_bytes) >= 4, timeout=3.0
                        )
                    )
                finally:
                    forwarder.stop()

        self.assertEqual(client.sent_bytes[0], b"\x00\x00" + init_bytes)
        self.assertEqual(client.sent_bytes[1], b"\x00\x01" + media1_bytes)
        self.assertEqual(client.sent_bytes[2], b"\x00\x01" + media2_bytes)
        self.assertEqual(client.sent_bytes[3], b"\x00\x02")
        reconstructed = b"".join(frame[2:] for frame in client.sent_bytes[:3])
        self.assertEqual(reconstructed, full_mp4)

    def test_ws_late_join_snapshot_and_inference_sync_push(self) -> None:
        """后入连接补发双视角 init 帧与状态快照，随后接收对齐 batch 与 done 哨兵."""
        import core.redis_conn

        fake_sync_redis = FakeRedis(decode_responses=True)
        pipeline_state = {"status": "running"}

        with patch.object(
            core.redis_conn, "get_redis_client", return_value=fake_sync_redis
        ), AsyncLoopRunner() as runner:
            sync = self.InferenceSync(
                expected_sources={"voice"}, total_sec=120.0
            )
            stream = InferenceStream(fps=30.0)
            ws_handler = self.WSHandler()
            ws_handler.set_event_loop(runner.loop)
            ws_handler.set_state_refs(120.0, pipeline_state, sync)
            sync.set_push_callback(ws_handler.push)

            front_init = _make_mp4_box(b"ftyp", b"front")
            pop_init = _make_mp4_box(b"ftyp", b"pop")
            ws_handler.send_vis_chunk("front", "init", front_init)
            ws_handler.send_vis_chunk("pop", "init", pop_init)
            stream.update_module_time("voice", 12.5)
            stream.push_display(
                "voice",
                {"localSec": 12.0, "tag": "voice", "data": {"text": "一回路"}},
            )

            late_client = FakeWebSocket()
            runner.run(ws_handler.connect(late_client))

            self.assertEqual(
                late_client.sent_bytes,
                [b"\x00\x00" + front_init, b"\x01\x00" + pop_init],
            )
            snapshot = json.loads(late_client.sent_texts[0])
            self.assertEqual(
                snapshot,
                {
                    "source": "status",
                    "totalDuration": 120.0,
                    "globalSec": 12.5,
                    "status": "running",
                },
            )

            sync._try_finish_or_push(sync._compute_global_sec())
            stream.mark_owned_done({"voice"}, default_sec=12.5)
            sync._try_finish_or_push(sync._compute_global_sec())

            self.assertTrue(
                late_client.wait_for(
                    lambda: any(
                        json.loads(msg).get("source") == "done"
                        for msg in late_client.sent_texts
                    ),
                    timeout=3.0,
                )
            )

        decoded = [json.loads(msg) for msg in late_client.sent_texts]
        voice_batches = [msg for msg in decoded if "voice" in msg]
        self.assertEqual(len(voice_batches), 1)
        self.assertEqual(voice_batches[0]["globalSec"], 12.5)
        self.assertEqual(voice_batches[0]["voice"][0]["data"]["text"], "一回路")
        self.assertEqual(decoded[-1], {"source": "done"})


if __name__ == "__main__":
    unittest.main()
