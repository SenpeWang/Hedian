"""身份状态机、注视关注度与工位场景配置单元测试."""

from __future__ import annotations

import unittest

import numpy as np

from infra.config_manager import ConfigManager
from infra.path_manager import PathConfig
from infra.scene_config import load_scene
from perception.gaze.gaze_attention import GazeAttentionChecker, GazePoint
from perception.identity.role_lock import RoleLock
from perception.identity.station_state import StationMonitor


def _unit_vec(index: int, dim: int = 8) -> np.ndarray:
    """构造归一化正交特征向量."""
    vec = np.zeros(dim, dtype=np.float32)
    vec[index] = 1.0
    return vec


class TestStationMonitor(unittest.TestCase):
    """工位在岗/离岗状态机测试."""

    def test_away_debounce_return_and_close(self) -> None:
        """短暂离岗不触发告警, 超过阈值后触发 away_start/away_end 与收尾."""
        polygons = {
            "LEADER": [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)],
            "ROAD1": [(200.0, 0.0), (300.0, 0.0), (300.0, 100.0), (200.0, 100.0)],
        }
        mon = StationMonitor(polygons, away_hold_sec=2.0)

        self.assertEqual(mon.update(0.0, {"LEADER": (50.0, 50.0), "ROAD1": (250.0, 50.0)}), [])
        self.assertEqual(mon.update(1.0, {"LEADER": (150.0, 50.0), "ROAD1": (250.0, 50.0)}), [])
        self.assertFalse(mon.is_away("LEADER"))
        self.assertEqual(mon.update(1.5, {"LEADER": (50.0, 50.0), "ROAD1": (250.0, 50.0)}), [])

        self.assertEqual(mon.update(2.0, {"LEADER": (150.0, 50.0), "ROAD1": (250.0, 50.0)}), [])
        starts = mon.update(4.5, {"LEADER": (150.0, 50.0), "ROAD1": (250.0, 50.0)})
        self.assertEqual(len(starts), 1)
        self.assertEqual(starts[0]["type"], "away_start")
        self.assertEqual(starts[0]["start"], 2.0)
        self.assertTrue(mon.is_away("LEADER"))

        ends = mon.update(6.0, {"LEADER": (50.0, 50.0), "ROAD1": (250.0, 50.0)})
        self.assertEqual(len(ends), 1)
        self.assertEqual(ends[0]["type"], "away_end")
        self.assertEqual(ends[0]["duration"], 4.0)
        self.assertFalse(mon.is_away("LEADER"))

        mon.update(8.0, {"LEADER": (50.0, 50.0), "ROAD1": None})
        mon.update(11.0, {"LEADER": (50.0, 50.0), "ROAD1": None})
        closed = mon.close(13.0)
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed[0]["identity"], "ROAD1")
        self.assertEqual(closed[0]["duration"], 5.0)


class TestRoleLock(unittest.TestCase):
    """三角色身份锁定状态机测试."""

    def setUp(self) -> None:
        self.polygons = {
            "LEADER": [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)],
            "ROAD1": [(200.0, 0.0), (300.0, 0.0), (300.0, 100.0), (200.0, 100.0)],
            "ROAD2": [(400.0, 0.0), (500.0, 0.0), (500.0, 100.0), (400.0, 100.0)],
        }

    def test_register_cross_exclusive_and_fifo_cap(self) -> None:
        """底库注册防止近距离串人并按上限淘汰最旧模板."""
        lock = RoleLock(self.polygons, max_templates_per_role=2)
        self.assertTrue(lock.register("LEADER", _unit_vec(0)))
        self.assertFalse(lock.register("ROAD1", _unit_vec(0)))
        self.assertTrue(lock.register("ROAD1", _unit_vec(1)))
        self.assertTrue(lock.register("LEADER", _unit_vec(2)))
        self.assertTrue(lock.register("LEADER", _unit_vec(3)))
        self.assertEqual(len(lock.templates["LEADER"]), 2)

    def test_strong_dwell_lock_absent_release_and_elimination(self) -> None:
        """驻留确认锁定、离场超时释放及排除法补位."""
        lock = RoleLock(
            self.polygons,
            strong_time_sec=1.0,
            strong_passes=2,
            absent_hold_sec=2.0,
            elim_frames=2,
        )
        lock.register("LEADER", _unit_vec(0))
        lock.register("ROAD1", _unit_vec(1))
        lock.register("ROAD2", _unit_vec(2))

        people = [
            {"tid": 10, "center": (50.0, 50.0), "emb": _unit_vec(0)},
            {"tid": 20, "center": (250.0, 50.0), "emb": _unit_vec(1)},
            {"tid": 30, "center": (450.0, 50.0), "emb": None},
        ]
        lock.update(0.0, people)
        lock.update(0.6, people)
        locked = lock.update(1.2, people)
        self.assertEqual(locked["LEADER"], 10)
        self.assertEqual(locked["ROAD1"], 20)

        locked = lock.update(1.5, people)
        self.assertEqual(locked["ROAD2"], 30)

        only_road1 = [{"tid": 20, "center": (250.0, 50.0), "emb": None}]
        lock.update(2.0, only_road1)
        locked = lock.update(4.5, only_road1)
        self.assertIsNone(locked["LEADER"])
        self.assertIsNone(locked["ROAD2"])
        self.assertEqual(locked["ROAD1"], 20)


class TestGazeAttentionAndSceneConfig(unittest.TestCase):
    """注视关注度判定与工位配置文件加载测试."""

    def test_gaze_attention_displacement_threshold(self) -> None:
        """累计位移达到阈值判为转动关注, 不足则否."""
        checker = GazeAttentionChecker(min_turn_displacement=50.0, min_samples=3)
        self.assertFalse(checker.evaluate([GazePoint(0.0, 0.0, 0.0)]).has_turned)
        small = [GazePoint(0.0, 0.0, 0.0), GazePoint(100.0, 10.0, 0.0), GazePoint(200.0, 20.0, 0.0)]
        self.assertFalse(checker.evaluate(small).has_turned)
        large = [GazePoint(0.0, 0.0, 0.0), GazePoint(100.0, 30.0, 0.0), GazePoint(200.0, 60.0, 0.0)]
        self.assertTrue(checker.evaluate(large).has_turned)

    def test_load_scene_from_repo_workstations(self) -> None:
        """从仓库真实的 data/workstations.json 加载并换算工位多边形."""
        config = ConfigManager().to_dict()
        paths = PathConfig.from_config(config)
        scene = load_scene(config, paths.base_dir)
        self.assertEqual(set(scene.anchors.keys()), {"LEADER", "ROAD1", "ROAD2"})
        self.assertEqual(set(scene.polygons.keys()), {"LEADER", "ROAD1", "ROAD2"})
        poly_px = scene.polygon_px("LEADER")
        self.assertIsNotNone(poly_px)
        self.assertGreaterEqual(len(poly_px), 3)


if __name__ == "__main__":
    unittest.main()
