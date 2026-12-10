"""真实工位标定、角色锁定、视线关注度与规程告警端到端集成测试."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

import numpy as np

from core.config_manager import ConfigManager
from core.path_manager import PathConfig
from modules.gaze.gaze_attention import GazeAttentionChecker, GazePoint
from modules.identity.role_lock import RoleLock
from modules.identity.station_state import StationMonitor
from modules.tracker.scene_config import load_scene
from tests.helpers import FakeEventBus, ensure_redis_stub


def _unit_vec(index: int, dim: int = 8) -> np.ndarray:
    vec = np.zeros(dim, dtype=np.float32)
    vec[index] = 1.0
    return vec


def _polygon_center(points: list) -> tuple[float, float]:
    xs = [float(point[0]) for point in points]
    ys = [float(point[1]) for point in points]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


class TestIdentityGazeToRulesIntegration(unittest.TestCase):
    """串联真实 workstations.json -> RoleLock/StationMonitor/GazeAttentionChecker -> 规程落盘."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        from core.event_bus import EventTopic
        from rules.flow_recorder import FlowEventRecorder
        from rules.info_notice_rule import InfoNoticeRule
        from rules.personnel_status_rule import PersonnelStatusRule

        cls.EventTopic = EventTopic
        cls.FlowEventRecorder = FlowEventRecorder
        cls.InfoNoticeRule = InfoNoticeRule
        cls.PersonnelStatusRule = PersonnelStatusRule

    def test_real_workstations_role_lock_away_and_gaze_violations(self) -> None:
        """从真实 workstations.json 加载工位驱动 RoleLock/StationMonitor 并落盘违规记录."""
        repo_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        config = ConfigManager(os.path.join(repo_root, "config.yaml")).to_dict()
        paths = PathConfig.from_config(config, repo_root)
        scene = load_scene(config, paths.base_dir)
        polygons = {
            role: [(float(pt[0]), float(pt[1])) for pt in scene.polygon_px(role)]
            for role in scene.polygons
            if scene.polygon_px(role)
        }
        self.assertIn("LEADER", polygons)
        self.assertIn("ROAD1", polygons)

        lock = RoleLock(polygons, strong_time_sec=1.0, strong_passes=2)
        lock.register("LEADER", _unit_vec(0))
        lock.register("ROAD1", _unit_vec(1))
        monitor = StationMonitor(polygons, away_hold_sec=2.0)

        leader_xy = _polygon_center(polygons["LEADER"])
        road1_xy = _polygon_center(polygons["ROAD1"])

        people_present = [
            {"tid": 1, "center": leader_xy, "emb": _unit_vec(0)},
            {"tid": 2, "center": road1_xy, "emb": _unit_vec(1)},
        ]
        lock.update(0.0, people_present)
        lock.update(0.6, people_present)
        locked = lock.update(1.2, people_present)
        self.assertEqual(locked["LEADER"], 1)
        self.assertEqual(locked["ROAD1"], 2)

        bus = FakeEventBus()
        rule = self.PersonnelStatusRule({"gaze_away_sec": 60.0, "no_people_sec": 10.0})
        rule.subscribe_events(bus)
        self.addCleanup(rule.reset)

        monitor.update(2.0, {"LEADER": leader_xy, "ROAD1": road1_xy})
        monitor.update(4.0, {"LEADER": leader_xy, "ROAD1": None})
        away_events = monitor.update(7.0, {"LEADER": leader_xy, "ROAD1": None})
        away_events.extend(monitor.update(10.0, {"LEADER": leader_xy, "ROAD1": road1_xy}))

        for away_ev in away_events:
            sec = away_ev.get("end") or away_ev["start"]
            bus.publish(
                self.EventTopic.IDENTITY_AWAY,
                {
                    "event": away_ev["type"],
                    "identity": away_ev["identity"],
                    "duration_sec": away_ev.get("duration"),
                    "localSec": sec,
                },
                timestamp=sec,
            )

        bus.publish(
            self.EventTopic.GAZE_ALERT,
            {"localSec": 25.0, "away_duration": 62.0, "heads_count": 2},
            timestamp=25.0,
        )
        bus.publish(
            self.EventTopic.TRACKER_HEADCOUNT,
            {"localSec": 30.0, "count": 0},
            timestamp=30.0,
        )
        bus.publish(
            self.EventTopic.TRACKER_HEADCOUNT,
            {"localSec": 42.0, "count": 2},
            timestamp=42.0,
        )

        with tempfile.TemporaryDirectory() as tmp:
            rule.save_results(tmp)
            out_path = os.path.join(tmp, "rules", "personnel_status_violations.json")
            with open(out_path, encoding="utf-8") as file_obj:
                saved = json.load(file_obj)
            events = {item["event"] for item in saved["violations"]}
            self.assertEqual(
                events,
                {"STATION_AWAY_VIOLATION", "PANEL_VIOLATION", "NO_OPERATOR_VIOLATION"},
            )
            station_away = [
                item
                for item in saved["violations"]
                if item["event"] == "STATION_AWAY_VIOLATION"
            ][0]
            self.assertEqual(station_away["identity"], "ROAD1")
            self.assertEqual(station_away["duration"], 6.0)

    def test_gaze_attention_checker_drives_info_notice_rule(self) -> None:
        """GazeAttentionChecker 真实位移关注判定串联举手信号驱动信息通报闭环."""
        bus = FakeEventBus()
        info_rule = self.InfoNoticeRule()
        info_rule.subscribe_events(bus)
        recorder = self.FlowEventRecorder(bus)
        self.addCleanup(info_rule.reset)

        checker = GazeAttentionChecker(min_turn_displacement=50.0, min_samples=3)

        with tempfile.TemporaryDirectory() as tmp:
            recorder.set_result_dir(tmp)

            bus.publish(
                self.EventTopic.BEHAVIOR_HAND_RAISED,
                {"localSec": 10.0, "operator": "ROAD1"},
                timestamp=10.0,
            )
            bus.publish(
                self.EventTopic.VOICE_KEY_MOMENT,
                {"localSec": 11.0, "key_moment": "信息通报"},
                timestamp=11.0,
            )

            small_turn = checker.evaluate(
                [
                    GazePoint(12000.0, 100.0, 10.0),
                    GazePoint(12500.0, 110.0, 10.0),
                    GazePoint(13000.0, 120.0, 10.0),
                ]
            )
            self.assertFalse(small_turn.has_turned)

            real_turn = checker.evaluate(
                [
                    GazePoint(13500.0, 100.0, 10.0),
                    GazePoint(14000.0, 130.0, 10.0),
                    GazePoint(14500.0, 165.0, 10.0),
                ]
            )
            self.assertTrue(real_turn.has_turned)

            bus.publish(
                self.EventTopic.GAZE_ATTENTION,
                {"localSec": 14.5, "has_turned": real_turn.has_turned},
                timestamp=14.5,
            )
            bus.publish(
                self.EventTopic.VOICE_KEY_MOMENT,
                {"localSec": 16.0, "key_moment": "通报完毕"},
                timestamp=16.0,
            )

            flow_path = os.path.join(tmp, "rules", "flow_events.json")
            with open(flow_path, encoding="utf-8") as file_obj:
                flows = json.load(file_obj)
            self.assertEqual(len(flows), 1)
            self.assertEqual(flows[0]["flow_type"], "info_notice")
            self.assertTrue(flows[0]["content_checklist"]["raise_hand_and_shout"])
            self.assertTrue(flows[0]["content_checklist"]["others_attended"])
            self.assertTrue(flows[0]["content_checklist"]["shout_finished"])
