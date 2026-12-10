"""核心基础设施单元测试."""

from __future__ import annotations

import io
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from core.base_storage import BaseStorage, write_json_atomic
from core.config_manager import ConfigManager
from core.geometry import point_in_polygon
from core.inference_stream import InferenceStream, _fine_source, _progress_field
from core.path_manager import PathConfig
from core.vis_encoder import _read_box
from tests.helpers import FakeRedis, ensure_redis_stub


def _make_box(box_type: bytes, body: bytes) -> bytes:
    """构造标准 ISO BMFF box 字节流."""
    total_size = 8 + len(body)
    return struct.pack(">I", total_size) + box_type + body


class TestConfigAndPaths(unittest.TestCase):
    """ConfigManager 与 PathConfig 测试."""

    def test_config_manager_loads_repo_yaml(self) -> None:
        """真实 config.yaml 加载与浅拷贝隔离."""
        config_manager = ConfigManager()
        self.assertGreater(config_manager.fps, 0)
        self.assertEqual(config_manager.gpu_default, "0")
        self.assertIn("tracker", config_manager.gpu_map)
        copied = config_manager.to_dict()
        copied["app"] = {}
        self.assertGreater(config_manager.fps, 0)

    def test_config_manager_missing_file_uses_defaults(self) -> None:
        """配置文件缺失时不报错并返回默认兜底常量."""
        config_manager = ConfigManager("/nonexistent_dir_xyz/missing_config.yaml")
        self.assertEqual(config_manager.fps, 30.0)
        self.assertEqual(config_manager.gpu_default, "0")
        self.assertEqual(config_manager.gpu, "0")
        self.assertEqual(config_manager.gpu_map, {})
        self.assertEqual(config_manager.video_path, "")
        self.assertEqual(config_manager.to_dict(), {})

    def test_path_config_resolution_and_dirs(self) -> None:
        """PathConfig 模型路径与结果目录自动创建."""
        with tempfile.TemporaryDirectory() as tmp:
            paths = PathConfig.from_config(
                {
                    "paths": {
                        "data_root": os.path.join(tmp, "data"),
                        "model_root": os.path.join(tmp, "models"),
                        "result_root": os.path.join(tmp, "results"),
                    }
                },
                base_dir=tmp,
            )
            self.assertEqual(
                paths.get_model_path("tracker", "best.pt"),
                Path(tmp) / "models" / "tracker" / "best.pt",
            )
            res_file = paths.get_result_path("run1", "voice", "out.json")
            self.assertTrue(res_file.parent.is_dir())
            self.assertEqual(res_file.name, "out.json")
            run_dir = paths.get_result_dir("run1")
            self.assertTrue(run_dir.is_dir())


class TestGeometry(unittest.TestCase):
    """共享几何函数 point_in_polygon 测试."""

    def test_point_in_polygon_sequence_and_ndarray(self) -> None:
        """同时兼容 Python 序列与 NumPy ndarray 多边形输入."""
        square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        self.assertTrue(point_in_polygon((5.0, 5.0), square))
        self.assertFalse(point_in_polygon((15.0, 5.0), square))
        self.assertFalse(point_in_polygon((1.0, 1.0), [(0.0, 0.0), (1.0, 1.0)]))
        self.assertFalse(point_in_polygon((1.0, 1.0), None))

        arr = np.array(square, dtype=np.float32)
        self.assertTrue(point_in_polygon((5.0, 5.0), arr))
        self.assertFalse(point_in_polygon((-1.0, 5.0), arr))

    def test_station_state_reexports_shared_geometry(self) -> None:
        """station_state 与 core.geometry 共用同一份实现."""
        from modules.identity.station_state import point_in_polygon as station_pip

        self.assertIs(station_pip, point_in_polygon)


class TestStorageLayer(unittest.TestCase):
    """原子存储与各业务 Storage 单元测试."""

    def test_write_json_atomic_and_base_storage(self) -> None:
        """write_json_atomic 与 BaseStorage 不残留 .tmp 且输出 UTF-8."""
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "sample.json")
            write_json_atomic(target, {"msg": "核电监护"})
            self.assertFalse(os.path.exists(f"{target}.tmp"))
            with open(target, "r", encoding="utf-8") as file_obj:
                self.assertEqual(json.load(file_obj), {"msg": "核电监护"})

            paths = PathConfig.from_config({"paths": {"result_root": tmp}}, base_dir=tmp)
            storage = BaseStorage(paths, "test_mod")
            self.assertTrue(storage._save_json_atomic("a.json", "r1", [1, 2]))
            saved = paths.get_result_path("r1", "test_mod", "a.json")
            self.assertTrue(saved.is_file())

    def test_gaze_voice_identity_and_behavior_storage(self) -> None:
        """验证 GazeStorage / VoiceStorage / IdentityStorage / BehaviorStorage."""
        ensure_redis_stub()
        from modules.behavior.storage_behavior import BehaviorStorage
        from modules.gaze.storage_gaze import GazeStorage
        from modules.identity.storage_identity import IdentityStorage
        from modules.voice.storage_voice import VoiceStorage

        with tempfile.TemporaryDirectory() as tmp:
            paths = PathConfig.from_config({"paths": {"result_root": tmp}}, base_dir=tmp)

            gaze = GazeStorage(paths)
            gaze.save_key_moments("r1", [])
            self.assertFalse(
                paths.get_result_path("r1", "gaze", "gaze_key_moments.json").exists()
            )
            gaze.save_key_moments("r1", [{"localSec": 1.0, "key_moment": "ALERT"}])
            self.assertTrue(
                paths.get_result_path("r1", "gaze", "gaze_key_moments.json").is_file()
            )

            voice = VoiceStorage(paths)
            voice.save_results(
                "r1",
                [
                    {"localSec": 1.0, "text": "请求监护", "key_moment": "请求监护"},
                    {"localSec": 3.0, "text": "好的"},
                ],
            )
            km = json.loads(
                paths.get_result_path("r1", "voice", "voice_key_moments.json").read_text("utf-8")
            )
            ft = json.loads(
                paths.get_result_path("r1", "voice", "voice_full_text.json").read_text("utf-8")
            )
            self.assertEqual(len(km), 1)
            self.assertEqual(km[0]["source"], "voice")
            self.assertEqual(ft["full_text"], "请求监护 好的")

            ident = IdentityStorage(paths)
            self.assertTrue(ident.save_key_moments("r1", [{"localSec": 2.0}]))
            self.assertTrue(ident.save_away_events("r1", [{"identity": "ROAD1"}]))
            self.assertTrue(ident.save_role_info("r1", {"LEADER": {"tid": 1}}, "1"))

            behavior = BehaviorStorage(paths)
            ev1 = {"localSec": 5.0, "key_moment": "举手", "source": "tracker"}
            ev2 = {"localSec": 2.0, "key_moment": "手指屏幕", "source": "behavior"}
            behavior.add_event("r1", ev1)
            behavior.add_event("r1", ev2)
            behavior.merge_events("r1", [ev1, ev2, {"localSec": 8.0, "key_moment": "指向文件"}])
            merged = json.loads(
                paths.get_result_path("r1", "behavior", "behavior_key_moments.json").read_text(
                    "utf-8"
                )
            )
            self.assertEqual([item["localSec"] for item in merged], [2.0, 5.0, 8.0])


class TestInferenceStreamAndVisEncoder(unittest.TestCase):
    """InferenceStream 与 fMP4 box 解析器测试."""

    def test_progress_field_mapping(self) -> None:
        """大类.细粒度映射与逆解析."""
        self.assertEqual(_progress_field("tracking"), "tracker.tracking")
        self.assertEqual(_progress_field("custom"), "custom.custom")
        self.assertEqual(_fine_source("tracker.tracking"), "tracking")
        self.assertEqual(_fine_source("voice"), "voice")

    def test_inference_stream_with_fake_redis(self) -> None:
        """InferenceStream 进度、事件推送与完成标记."""
        ensure_redis_stub()
        import core.redis_conn

        fake_redis = FakeRedis()
        with patch.object(core.redis_conn, "get_redis_client", return_value=fake_redis):
            stream = InferenceStream(fps=30.0)
            stream.update_module_time("tracking", 12.5)
            self.assertEqual(
                fake_redis.hashes["inference:progress"]["tracker.tracking"], "12.5"
            )
            stream.update_module_snapshot("tracker", {"count": 2})
            stream.push_display("progress", {"localSec": 12.5, "data": {"pct": 50.0}})
            stream.push_display("tracking", {"data": "missing_sec"})
            self.assertEqual(fake_redis.xlen("inference:results:all"), 1)
            stream.push_display("tracking", {"localSec": 12.5, "boxes": []})
            self.assertEqual(fake_redis.xlen("inference:results:all"), 2)
            stream.mark_owned_done({"tracking", "video_front"}, default_sec=0.0)
            self.assertEqual(
                fake_redis.hashes["inference:source_done"]["tracker.tracking"], "12.5"
            )
            self.assertEqual(
                fake_redis.hashes["inference:source_done"]["tracker.video_front"], "0.0"
            )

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

    def test_lazy_package_exports(self) -> None:
        """core / modules 延迟导出保留完整 __all__ 契约."""
        import core
        import modules

        self.assertIn("ConfigManager", dir(core))
        self.assertIs(core.ConfigManager, ConfigManager)
        self.assertIn("VoiceModule", modules.__all__)
        with self.assertRaises(AttributeError):
            getattr(core, "NoSuchSymbolXYZ")


class TestInferenceSyncLogic(unittest.TestCase):
    """InferenceSync 核心对齐水位、pending 排序、坏 JSON 清理与游标推进单元测试."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        from core.inference_sync import InferenceSync

        cls.InferenceSync = InferenceSync

    def test_compute_global_sec_filtering_rules(self) -> None:
        """global_sec 仅取 expected 且未结束、未近片尾 source 的最小进度."""
        import core.redis_conn

        fake_redis = FakeRedis()
        with patch.object(core.redis_conn, "get_redis_client", return_value=fake_redis):
            sync = self.InferenceSync(
                expected_sources={"voice", "tracking", "gaze"},
                total_sec=100.0,
            )
            fake_redis.hset("inference:progress", "tracker.tracking", "20.0")
            fake_redis.hset("inference:progress", "tracker.gaze", "99.0")
            fake_redis.hset("inference:progress", "voice.voice", "50.0")
            fake_redis.hset("inference:progress", "behavior.video_pop", "5.0")
            fake_redis.hset("inference:source_done", "voice.voice", "50.0")

            self.assertEqual(sync._compute_global_sec(), 20.0)

            fake_redis.hset("inference:source_done", "tracker.tracking", "20.0")
            self.assertEqual(sync._compute_global_sec(), float("inf"))

    def test_classify_parse_and_stream_cursor_advancement(self) -> None:
        """乱序事件按 local_sec 排序分割，坏 JSON 被标记删除且游标不回读."""
        import core.redis_conn

        fake_redis = FakeRedis()
        with patch.object(core.redis_conn, "get_redis_client", return_value=fake_redis):
            sync = self.InferenceSync(expected_sources={"voice"})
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

            entries = sync._read_stream_entries(count=10)
            self.assertEqual(len(entries), 3)
            sync._last_stream_id = entries[-1][0]
            self.assertEqual(sync._read_stream_entries(count=10), [])

            parsed, bad_ids = sync._parse_stream_entries(entries)
            self.assertEqual(len(parsed), 2)
            self.assertEqual(len(bad_ids), 1)

            ready, pending, done_ids = sync._classify_events(parsed, 10.0)
            self.assertEqual([item["localSec"] for item in ready], [5.0])
            self.assertEqual([sec for sec, _, _ in pending], [15.0])
            self.assertEqual(len(done_ids), 1)

            sync._pending_events = pending
            ready_next, pending_next, _ = sync._classify_events([], 20.0)
            self.assertEqual([item["localSec"] for item in ready_next], [15.0])
            self.assertEqual(pending_next, [])


if __name__ == "__main__":
    unittest.main()
