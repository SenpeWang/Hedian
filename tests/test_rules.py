"""规则引擎与制度状态机单元测试."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from tests.helpers import FakeEventBus, ensure_redis_stub


class TestRules(unittest.TestCase):
    """RuleRegistry 与各业务制度测试."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        from core.event_bus import EventTopic
        from rules.flow_recorder import FlowEventRecorder
        from rules.info_notice_rule import InfoNoticeRule
        from rules.normal_comm_rule import NormalCommRule
        from rules.personnel_status_rule import PersonnelStatusRule
        from rules.rule_base import RuleRegistry
        from rules.self_ticket_rule import SelfTicketRule
        from rules.supervision_rule import SupervisionRule

        cls.EventTopic = EventTopic
        cls.FlowEventRecorder = FlowEventRecorder
        cls.InfoNoticeRule = InfoNoticeRule
        cls.NormalCommRule = NormalCommRule
        cls.PersonnelStatusRule = PersonnelStatusRule
        cls.RuleRegistry = RuleRegistry
        cls.SelfTicketRule = SelfTicketRule
        cls.SupervisionRule = SupervisionRule

    def test_registry_discover_and_save_all(self) -> None:
        """RuleRegistry 自动发现全部 5 条制度并跳过基类与记录器."""
        registry = self.RuleRegistry()
        registry.discover(
            {
                "rules": {
                    "params": {
                        "personnel_status": {"gaze_away_sec": 30.0, "no_people_sec": 5.0}
                    }
                }
            }
        )
        for rule_name in (
            "info_notice",
            "normal_comm",
            "personnel_status",
            "self_ticket",
            "supervision",
        ):
            self.assertIsNotNone(registry.get_rule(rule_name))
        self.assertIsNone(registry.get_rule("rule_base"))
        self.assertIsNone(registry.get_rule("flow_recorder"))

        with tempfile.TemporaryDirectory() as tmp:
            registry.save_all_results(tmp)
            ps_file = os.path.join(tmp, "rules", "personnel_status_violations.json")
            self.assertTrue(os.path.isfile(ps_file))
            with open(ps_file, encoding="utf-8") as file_obj:
                saved = json.load(file_obj)
            self.assertEqual(saved["thresholds"]["gaze_away_sec"], 30.0)
            self.assertEqual(saved["thresholds"]["no_people_sec"], 5.0)

    def test_flow_recorder_merges_and_persists(self) -> None:
        """FlowEventRecorder 合并 FLOW_STARTED / FLOW_ENDED 并落盘."""
        bus = FakeEventBus()
        recorder = self.FlowEventRecorder(bus)
        with tempfile.TemporaryDirectory() as tmp:
            recorder.set_result_dir(tmp)
            bus.publish(
                self.EventTopic.FLOW_STARTED,
                {
                    "flow_id": 1,
                    "flow_type": "normal_comm",
                    "flow_start_sec": 10.0,
                    "start_source": "voice",
                },
                timestamp=10.0,
            )
            bus.publish(
                self.EventTopic.FLOW_ENDED,
                {
                    "flow_id": 1,
                    "flow_type": "normal_comm",
                    "flow_start_sec": 10.0,
                    "flow_end_sec": 15.5,
                    "end_source": "recv_ack",
                },
                timestamp=15.5,
            )
            out_path = os.path.join(tmp, "rules", "flow_events.json")
            with open(out_path, encoding="utf-8") as file_obj:
                saved = json.load(file_obj)
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0]["flow_continue_sec"], 5.5)
            self.assertEqual(saved[0]["end_source"], "recv_ack")
            recorder.reset()

    def test_info_notice_rule_lifecycle(self) -> None:
        """InfoNoticeRule 举手关联、注视确认与通报完毕收尾."""
        bus = FakeEventBus()
        rule = self.InfoNoticeRule()
        rule.subscribe_events(bus)
        self.addCleanup(rule.reset)

        bus.publish(self.EventTopic.BEHAVIOR_HAND_RAISED, {"localSec": 8.0}, timestamp=8.0)
        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 10.0, "key_moment": "信息通报"},
            timestamp=10.0,
        )
        self.assertTrue(rule.is_active())

        bus.publish(
            self.EventTopic.GAZE_ATTENTION,
            {"localSec": 12.0, "has_turned": True},
            timestamp=12.0,
        )
        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 15.0, "key_moment": "通报完毕"},
            timestamp=15.0,
        )
        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 16.0, "key_moment": "收到"},
            timestamp=16.0,
        )
        self.assertFalse(rule.is_active())

        ended = [
            event["data"]
            for event in bus.published
            if event["type"] == self.EventTopic.FLOW_ENDED
        ]
        self.assertEqual(len(ended), 1)
        self.assertEqual(ended[0]["flow_continue_sec"], 5.0)
        self.assertTrue(ended[0]["content_checklist"]["raise_hand_and_shout"])
        self.assertTrue(ended[0]["content_checklist"]["others_attended"])
        self.assertTrue(ended[0]["content_checklist"]["shout_finished"])
        self.assertFalse(ended[0]["content_checklist"]["received_acknowledged"])

    def test_normal_comm_rule_same_sentence_and_retrigger(self) -> None:
        """NormalCommRule 同句应答立即结束与新沟通顶掉旧沟通."""
        bus = FakeEventBus()
        rule = self.NormalCommRule()
        rule.subscribe_events(bus)
        self.addCleanup(rule.reset)

        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {
                "localSec": 10.0,
                "key_moment": "一回路",
                "keys": ["一回路", "请讲", "收到"],
            },
            timestamp=10.0,
        )
        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {
                "localSec": 10.5,
                "key_moment": "请讲",
                "keys": ["一回路", "请讲", "收到"],
            },
            timestamp=10.5,
        )
        self.assertFalse(rule.is_active())

        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 20.0, "key_moment": "二回路", "keys": ["二回路"]},
            timestamp=20.0,
        )
        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 21.0, "key_moment": "请讲", "keys": ["请讲"]},
            timestamp=21.0,
        )
        self.assertTrue(rule.is_active())

        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 30.0, "key_moment": "机组长", "keys": ["机组长"]},
            timestamp=30.0,
        )
        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 31.0, "key_moment": "请讲", "keys": ["请讲"]},
            timestamp=31.0,
        )
        self.assertTrue(rule.is_active())
        closed = rule.finalize()
        self.assertIsNotNone(closed)
        self.assertFalse(rule.is_active())

        ended = [
            event["data"]
            for event in bus.published
            if event["type"] == self.EventTopic.FLOW_ENDED
        ]
        self.assertEqual(
            [item["end_source"] for item in ended],
            ["recv_ack", "new_comm", "finalize"],
        )

    def test_normal_comm_timeout_and_window_expiry(self) -> None:
        """NormalCommRule 超过 3s 窗口不误触发及 50s 超时自动关闭."""
        bus = FakeEventBus()
        rule = self.NormalCommRule()
        rule.subscribe_events(bus)
        self.addCleanup(rule.reset)

        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 10.0, "key_moment": "一回路", "keys": ["一回路"]},
            timestamp=10.0,
        )
        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 14.5, "key_moment": "请讲", "keys": ["请讲"]},
            timestamp=14.5,
        )
        self.assertFalse(rule.is_active())

        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 20.0, "key_moment": "二回路", "keys": ["二回路"]},
            timestamp=20.0,
        )
        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 21.0, "key_moment": "请讲", "keys": ["请讲"]},
            timestamp=21.0,
        )
        self.assertTrue(rule.is_active())

        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 72.0, "key_moment": "核实", "keys": ["核实"]},
            timestamp=72.0,
        )
        self.assertFalse(rule.is_active())
        ended = [
            event["data"]
            for event in bus.published
            if event["type"] == self.EventTopic.FLOW_ENDED
        ]
        self.assertEqual(ended[-1]["end_source"], "timeout")

    def test_info_notice_window_and_negative_attention(self) -> None:
        """InfoNoticeRule 超过 5s 举手不关联，has_turned=False 不误计关注."""
        bus = FakeEventBus()
        rule = self.InfoNoticeRule()
        rule.subscribe_events(bus)
        self.addCleanup(rule.reset)

        bus.publish(self.EventTopic.BEHAVIOR_HAND_RAISED, {"localSec": 1.0}, timestamp=1.0)
        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 8.0, "key_moment": "信息通报"},
            timestamp=8.0,
        )
        bus.publish(
            self.EventTopic.GAZE_ATTENTION,
            {"localSec": 10.0, "has_turned": False},
            timestamp=10.0,
        )
        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 12.0, "key_moment": "通报完毕"},
            timestamp=12.0,
        )
        ended = [
            event["data"]
            for event in bus.published
            if event["type"] == self.EventTopic.FLOW_ENDED
        ]
        self.assertFalse(ended[-1]["content_checklist"]["raise_hand_and_shout"])
        self.assertFalse(ended[-1]["content_checklist"]["others_attended"])

    def test_self_ticket_rule_flow_and_device_code(self) -> None:
        """SelfTicketRule 流程启动、设备码登记与新票顶掉旧票."""
        bus = FakeEventBus()
        rule = self.SelfTicketRule()
        rule.subscribe_events(bus)
        self.addCleanup(rule.reset)

        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 2.0, "key_moment": "1EAS001PO"},
            timestamp=2.0,
        )
        self.assertFalse(rule.is_active())

        rule._start_flow(5.0, "1EAS001PO")
        self.assertTrue(rule.is_active())
        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 6.0, "key_moment": "1EAS001PO"},
            timestamp=6.0,
        )
        rule._start_flow(12.0, "T1RPA002")
        flow = rule.finalize()
        self.assertEqual(flow["device_code"], "T1RPA002")

        ended = [
            event["data"]
            for event in bus.published
            if event["type"] == self.EventTopic.FLOW_ENDED
        ]
        self.assertEqual(ended[0]["end_source"], "new_ticket")
        self.assertTrue(ended[0]["code_read"])
        self.assertEqual(ended[1]["end_source"], "finalize")

    def test_supervision_rule_unbound_and_bound_flows(self) -> None:
        """SupervisionRule 未到位告警、距离绑定与解绑结束."""
        bus = FakeEventBus()
        rule = self.SupervisionRule({"bind_hold_sec": 3.0, "unbind_hold_sec": 2.0})
        rule.subscribe_events(bus)
        self.addCleanup(rule.reset)

        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 5.0, "key_moment": "请求监护"},
            timestamp=5.0,
        )
        self.assertTrue(rule.is_active())
        closed_unbound = rule.finalize()
        self.assertFalse(closed_unbound["is_supervised"])
        self.assertTrue(
            any(
                event["type"] == self.EventTopic.RULE_KEY_MOMENT
                and event["data"]["key_moment"] == "监护员未到位（未监护）"
                for event in bus.published
            )
        )

        bus.publish(
            self.EventTopic.VOICE_KEY_MOMENT,
            {"localSec": 20.0, "key_moment": "请求监护"},
            timestamp=20.0,
        )
        bus.publish(
            self.EventTopic.TRACKER_PROXIMITY,
            {"localSec": 21.0, "operator": "ROAD1", "state": "监护中"},
            timestamp=21.0,
        )
        bus.publish(
            self.EventTopic.TRACKER_PROXIMITY,
            {"localSec": 24.5, "operator": "ROAD1", "state": "监护中"},
            timestamp=24.5,
        )
        self.assertTrue(
            any(
                event["type"] == self.EventTopic.RULE_KEY_MOMENT
                and event["data"]["key_moment"] == "监护员已到位监护ROAD1"
                for event in bus.published
            )
        )

        bus.publish(
            self.EventTopic.BEHAVIOR_FINGER_SCREEN,
            {"localSec": 25.0},
            timestamp=25.0,
        )
        bus.publish(
            self.EventTopic.BEHAVIOR_FINGER_FILE,
            {"localSec": 26.0},
            timestamp=26.0,
        )
        bus.publish(
            self.EventTopic.TRACKER_PROXIMITY,
            {"localSec": 27.0, "operator": "ROAD1", "state": "未监护"},
            timestamp=27.0,
        )
        bus.publish(
            self.EventTopic.TRACKER_PROXIMITY,
            {"localSec": 29.5, "operator": "ROAD1", "state": "未监护"},
            timestamp=29.5,
        )
        self.assertFalse(rule.is_active())

        ended = [
            event["data"]
            for event in bus.published
            if event["type"] == self.EventTopic.FLOW_ENDED
        ]
        self.assertTrue(ended[-1]["is_supervised"])
        self.assertEqual(ended[-1]["target_role"], "ROAD1")
        self.assertTrue(ended[-1]["content_checklist"]["finger_screen"])
        self.assertTrue(ended[-1]["content_checklist"]["finger_file"])

    def test_personnel_status_rule_violations_and_headcount(self) -> None:
        """PersonnelStatusRule 正常人数更新、无人值守窗口与工位离岗回填."""
        bus = FakeEventBus()
        rule = self.PersonnelStatusRule({"gaze_away_sec": 60.0, "no_people_sec": 10.0})
        rule.subscribe_events(bus)
        self.addCleanup(rule.reset)

        with tempfile.TemporaryDirectory() as tmp:
            bus.publish(
                self.EventTopic.TRACKER_HEADCOUNT,
                {"localSec": 1.0, "count": 2},
                timestamp=1.0,
            )
            bus.publish(
                self.EventTopic.TRACKER_HEADCOUNT,
                {"localSec": 5.0, "count": 0},
                timestamp=5.0,
            )
            bus.publish(
                self.EventTopic.TRACKER_HEADCOUNT,
                {"localSec": 10.0, "count": 1},
                timestamp=10.0,
            )
            rule.save_results(tmp)
            out_path = os.path.join(tmp, "rules", "personnel_status_violations.json")
            with open(out_path, encoding="utf-8") as file_obj:
                self.assertEqual(json.load(file_obj)["count"], 0)

            bus.publish(
                self.EventTopic.TRACKER_HEADCOUNT,
                {"localSec": 20.0, "count": 0},
                timestamp=20.0,
            )
            bus.publish(
                self.EventTopic.TRACKER_HEADCOUNT,
                {"localSec": 32.0, "count": 2},
                timestamp=32.0,
            )
            bus.publish(
                self.EventTopic.GAZE_ALERT,
                {"localSec": 40.0, "away_duration": 30.0, "heads_count": 2},
                timestamp=40.0,
            )
            bus.publish(
                self.EventTopic.GAZE_ALERT,
                {"localSec": 45.0, "away_duration": 62.0, "heads_count": 2},
                timestamp=45.0,
            )
            bus.publish(
                self.EventTopic.IDENTITY_AWAY,
                {"localSec": 50.0, "identity": "ROAD1", "event": "away_start"},
                timestamp=50.0,
            )
            bus.publish(
                self.EventTopic.IDENTITY_AWAY,
                {
                    "localSec": 55.0,
                    "identity": "ROAD1",
                    "event": "away_end",
                    "duration_sec": 5.0,
                },
                timestamp=55.0,
            )

            rule.save_results(tmp)
            with open(out_path, encoding="utf-8") as file_obj:
                saved = json.load(file_obj)
            self.assertEqual(saved["count"], 3)
            violations = saved["violations"]
            self.assertEqual(violations[0]["event"], "NO_OPERATOR_VIOLATION")
            self.assertEqual(violations[0]["duration"], 12.0)
            self.assertEqual(violations[1]["event"], "PANEL_VIOLATION")
            self.assertEqual(violations[2]["event"], "STATION_AWAY_VIOLATION")
            self.assertEqual(violations[2]["duration"], 5.0)


if __name__ == "__main__":
    unittest.main()
