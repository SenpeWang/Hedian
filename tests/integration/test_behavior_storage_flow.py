"""HandRaiser 与 BehaviorStorage 跨实例写盘合并及规程消费集成测试."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

import numpy as np

from core.path_manager import PathConfig
from modules.tracker.multi_object_tracker import STrack
from tests.helpers import FakeEventBus, ensure_redis_stub


class _StubPoseDetector:
    """返回固定高举手臂骨架的轻量检测桩."""

    def __init__(self, keypoints: np.ndarray, bbox: list[float]) -> None:
        self._keypoints = keypoints
        self._bbox = bbox

    def detect_pose(self, _frame: np.ndarray) -> list[dict]:
        return [{"box": list(self._bbox), "keypoints": self._keypoints.copy()}]


class TestBehaviorStorageFlowIntegration(unittest.TestCase):
    """验证 HandRaiser 触发 -> BehaviorStorage 双实例并发写与合并 -> 信息通报/监护消费."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        from core.event_bus import EventTopic
        from modules.behavior.hand_raiser import HandRaiser
        from modules.behavior.storage_behavior import BehaviorStorage
        from rules.info_notice_rule import InfoNoticeRule
        from rules.supervision_rule import SupervisionRule

        cls.EventTopic = EventTopic
        cls.HandRaiser = HandRaiser
        cls.BehaviorStorage = BehaviorStorage
        cls.InfoNoticeRule = InfoNoticeRule
        cls.SupervisionRule = SupervisionRule

    def test_hand_raiser_concurrent_storage_and_rule_consumption(self) -> None:
        """HandRaiser 检出举手经双 BehaviorStorage 实例合并落盘, 且下游规程联动成功."""
        keypoints = np.zeros((17, 3), dtype=np.float32)
        keypoints[5] = [100.0, 120.0, 0.9]
        keypoints[7] = [100.0, 80.0, 0.9]
        keypoints[9] = [100.0, 30.0, 0.9]

        bbox = [60.0, 40.0, 160.0, 260.0]
        detector = _StubPoseDetector(keypoints, bbox)
        raiser = self.HandRaiser(
            detector=detector,
            consec_raise=2,
            consec_idle=2,
            cooldown_frames=10,
            frame_step=1,
        )
        track = STrack(track_id=1, bbox=np.array(bbox, dtype=np.float32), score=0.95, identity="ROAD1")

        bus = FakeEventBus()
        info_rule = self.InfoNoticeRule()
        sup_rule = self.SupervisionRule({"bind_hold_sec": 1.0, "unbind_hold_sec": 1.0})
        info_rule.subscribe_events(bus)
        sup_rule.subscribe_events(bus)
        self.addCleanup(info_rule.reset)
        self.addCleanup(sup_rule.reset)

        dummy_frame = np.zeros((10, 10, 3), dtype=np.uint8)
        self.assertEqual(raiser.check(dummy_frame, [track], frame_count=0), [])
        raised = raiser.check(dummy_frame, [track], frame_count=1)
        self.assertEqual(raised, [(1, "ROAD1")])

        with tempfile.TemporaryDirectory() as tmp:
            paths = PathConfig.from_config({"paths": {"result_root": tmp}}, base_dir=tmp)
            tracker_storage = self.BehaviorStorage(paths)
            behavior_storage = self.BehaviorStorage(paths)

            stream_pushed = []
            bus.publish(
                self.EventTopic.VOICE_KEY_MOMENT,
                {"localSec": 8.0, "key_moment": "请求监护"},
                timestamp=8.0,
            )

            for track_id, identity in raised:
                tracker_storage.report_hand_raise(
                    bus,
                    "run_beh",
                    identity,
                    timestamp=10.0,
                    track_id=track_id,
                    inference_fn=lambda src, data: stream_pushed.append((src, data)),
                )

            bus.publish(
                self.EventTopic.VOICE_KEY_MOMENT,
                {"localSec": 12.0, "key_moment": "信息通报"},
                timestamp=12.0,
            )
            notice_flow = info_rule.finalize()
            self.assertTrue(notice_flow["content_checklist"]["raise_hand_and_shout"])
            self.assertEqual(sup_rule._last_hand_raise_ts, 10.0)
            self.assertEqual(sup_rule._last_hand_raise_role, "ROAD1")

            screen_event = {
                "localSec": 4.0,
                "key_moment": "ROAD1手指屏幕",
                "source": "behavior",
            }
            file_event = {
                "localSec": 14.0,
                "key_moment": "LEADER指向文件",
                "source": "behavior",
            }
            behavior_storage.add_event("run_beh", screen_event)
            behavior_storage.merge_events(
                "run_beh",
                [
                    {"localSec": 10.0, "key_moment": "ROAD1举手", "source": "behavior"},
                    screen_event,
                    file_event,
                ],
            )

            out_path = paths.get_result_path(
                "run_beh", "behavior", "behavior_key_moments.json"
            )
            self.assertTrue(out_path.is_file())
            self.assertFalse(os.path.exists(f"{out_path}.tmp"))
            saved = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual([item["localSec"] for item in saved], [4.0, 10.0, 14.0])
            self.assertEqual(stream_pushed[0][1]["tag"], "HAND_RAISED")
            self.assertEqual(stream_pushed[0][1]["data"]["operator"], "ROAD1")
