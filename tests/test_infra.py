"""基础设施层（infra）单元测试."""

from __future__ import annotations

import json
import logging
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np

from infra.base_storage import BaseStorage, write_json_atomic
from infra.config_manager import ConfigManager
from infra.geometry import point_in_polygon
from infra.logger import add_root_file_handler, redirect_file_logger
from infra.path_manager import PathConfig
from infra.scene_config import IDENTITIES, SceneConfig, load_scene
from tests.helpers import ensure_redis_stub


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
        self.assertFalse(hasattr(config_manager, "gpu"))
        self.assertEqual(config_manager.gpu_map, {})
        self.assertEqual(config_manager.video_path, "")
        self.assertEqual(config_manager.to_dict(), {})

    def test_path_config_resolution_and_dirs(self) -> None:
        """PathConfig 模型路径与结果目录自动创建."""
        with tempfile.TemporaryDirectory() as temp_dir:
            paths = PathConfig.from_config(
                {
                    "paths": {
                        "data_root": os.path.join(temp_dir, "data"),
                        "model_root": os.path.join(temp_dir, "models"),
                        "result_root": os.path.join(temp_dir, "results"),
                    }
                },
                base_dir=temp_dir,
            )
            self.assertEqual(
                paths.get_model_path("tracker", "best.pt"),
                Path(temp_dir) / "models" / "tracker" / "best.pt",
            )
            result_file = paths.get_result_path("run1", "voice", "out.json")
            self.assertTrue(result_file.parent.is_dir())
            self.assertEqual(result_file.name, "out.json")
            run_dir = paths.get_result_dir("run1")
            self.assertTrue(run_dir.is_dir())


class TestGeometryAndSceneConfig(unittest.TestCase):
    """共享几何函数与 SceneConfig 加载测试."""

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

    def test_no_redundant_compat_reexports(self) -> None:
        """验证已清理包级几何重导出与跟踪器多余导出."""
        import perception.identity as identity_pkg
        from perception.tracker import multi_object_tracker

        self.assertNotIn("point_in_polygon", identity_pkg.__all__)
        self.assertNotIn("STrack", multi_object_tracker.__all__)
        self.assertNotIn("VALID_IDENTITIES", multi_object_tracker.__all__)

    def test_load_scene_from_repo_and_missing_fallback(self) -> None:
        """load_scene 从真实 workstations.json 加载且缺省安全回退."""
        repo_root = Path(__file__).resolve().parent.parent
        config_dict = ConfigManager(str(repo_root / "config.yaml")).to_dict()
        scene = load_scene(config_dict, repo_root)
        self.assertIsInstance(scene, SceneConfig)
        self.assertEqual(IDENTITIES, ("LEADER", "ROAD1", "ROAD2"))
        self.assertIn("LEADER", scene.polygons)

        with tempfile.TemporaryDirectory() as temp_dir:
            fallback = load_scene({"scene": {"room_id": 9, "workstations": "missing.json"}}, Path(temp_dir))
            self.assertEqual(fallback.room_id, "9")
            self.assertEqual(fallback.anchors, {})
            self.assertEqual(fallback.polygons, {})


class TestStorageAndLazyExports(unittest.TestCase):
    """原子存储、各业务 Storage 与 infra 延迟导出测试."""

    def test_write_json_atomic_and_base_storage(self) -> None:
        """write_json_atomic 与 BaseStorage 不残留 .tmp 且输出 UTF-8."""
        with tempfile.TemporaryDirectory() as temp_dir:
            target = os.path.join(temp_dir, "sample.json")
            write_json_atomic(target, {"msg": "核电监护"})
            self.assertFalse(os.path.exists(f"{target}.tmp"))
            with open(target, encoding="utf-8") as file_obj:
                self.assertEqual(json.load(file_obj), {"msg": "核电监护"})

            paths = PathConfig.from_config({"paths": {"result_root": temp_dir}}, base_dir=temp_dir)
            storage = BaseStorage(paths, "test_mod")
            self.assertTrue(storage._save_json_atomic("a.json", "r1", [1, 2]))
            saved = paths.get_result_path("r1", "test_mod", "a.json")
            self.assertTrue(saved.is_file())

    def test_gaze_voice_identity_and_behavior_storage(self) -> None:
        """验证 GazeStorage / VoiceStorage / IdentityStorage / BehaviorStorage."""
        ensure_redis_stub()
        from perception.behavior.storage_behavior import BehaviorStorage
        from perception.gaze.storage_gaze import GazeStorage
        from perception.identity.storage_identity import IdentityStorage
        from perception.voice.storage_voice import VoiceStorage

        with tempfile.TemporaryDirectory() as temp_dir:
            paths = PathConfig.from_config({"paths": {"result_root": temp_dir}}, base_dir=temp_dir)

            gaze = GazeStorage(paths)
            gaze.save_key_moments("r1", [])
            self.assertFalse(paths.get_result_path("r1", "gaze", "gaze_key_moments.json").exists())
            gaze.save_key_moments("r1", [{"localSec": 1.0, "key_moment": "ALERT"}])
            self.assertTrue(paths.get_result_path("r1", "gaze", "gaze_key_moments.json").is_file())

            voice = VoiceStorage(paths)
            voice.save_results(
                "r1",
                [
                    {"localSec": 1.0, "text": "请求监护", "key_moment": "请求监护"},
                    {"localSec": 3.0, "text": "好的"},
                ],
            )
            key_moments_path = paths.get_result_path("r1", "voice", "voice_key_moments.json")
            full_text_path = paths.get_result_path("r1", "voice", "voice_full_text.json")
            key_moments = json.loads(key_moments_path.read_text("utf-8"))
            full_text_payload = json.loads(full_text_path.read_text("utf-8"))
            self.assertEqual(len(key_moments), 1)
            self.assertEqual(key_moments[0]["source"], "voice")
            self.assertEqual(full_text_payload["full_text"], "请求监护 好的")

            identity_storage = IdentityStorage(paths)
            self.assertTrue(identity_storage.save_key_moments("r1", [{"localSec": 2.0}]))
            self.assertTrue(identity_storage.save_away_events("r1", [{"identity": "ROAD1"}]))
            self.assertTrue(identity_storage.save_role_info("r1", {"LEADER": {"tid": 1}}, "1"))

            behavior = BehaviorStorage(paths)
            hand_raise_event = {"localSec": 5.0, "key_moment": "举手", "source": "tracker"}
            screen_point_event = {"localSec": 2.0, "key_moment": "手指屏幕", "source": "behavior"}
            behavior.add_event("r1", hand_raise_event)
            behavior.add_event("r1", screen_point_event)
            behavior.merge_events(
                "r1",
                [hand_raise_event, screen_point_event, {"localSec": 8.0, "key_moment": "指向文件"}],
            )
            merged = json.loads(paths.get_result_path("r1", "behavior", "behavior_key_moments.json").read_text("utf-8"))
            self.assertEqual([item["localSec"] for item in merged], [2.0, 5.0, 8.0])

    def test_lazy_package_exports(self) -> None:
        """infra / perception 延迟导出保留完整 __all__ 契约."""
        import infra
        import perception

        self.assertIn("ConfigManager", dir(infra))
        self.assertIs(infra.ConfigManager, ConfigManager)
        self.assertIn("SceneConfig", infra.__all__)
        self.assertIn("VoiceModule", perception.__all__)
        self.assertIn("BaseModule", perception.__all__)
        with self.assertRaises(AttributeError):
            _ = infra.NoSuchSymbolXYZ

    def test_add_root_file_handler_deduplicates_same_path(self) -> None:
        """同路径重复调用 add_root_file_handler 时仅保留单个 FileHandler."""
        with tempfile.TemporaryDirectory() as temp_dir:
            log_path = os.path.join(temp_dir, "run.log")
            redundant_path = os.path.join(temp_dir, ".", "run.log")

            try:
                add_root_file_handler(log_path)
                add_root_file_handler(redundant_path)

                root_logger = logging.getLogger()
                matching_handlers = [
                    handler
                    for handler in root_logger.handlers
                    if isinstance(handler, logging.FileHandler)
                    and os.path.abspath(handler.baseFilename) == os.path.abspath(log_path)
                ]
                self.assertEqual(len(matching_handlers), 1)

                logging.getLogger("test.dedup").info("single_entry_check")
                for handler in matching_handlers:
                    handler.flush()

                log_text = Path(log_path).read_text(encoding="utf-8")
                self.assertEqual(log_text.count("single_entry_check"), 1)
            finally:
                redirect_file_logger("")


if __name__ == "__main__":
    unittest.main()
