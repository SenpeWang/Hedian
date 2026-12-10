"""语音流式组装、关键词纠错与规程状态机端到端集成测试."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from modules.voice.sentence_assembler import SentenceAssembler
from modules.voice.speech_transcriber import process_transcribed_words
from tests.helpers import FakeEventBus, ensure_redis_stub


class TestVoiceToRulesIntegration(unittest.TestCase):
    """串联 SentenceAssembler -> process_transcribed_words -> RuleRegistry -> FlowEventRecorder."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        from core.event_bus import EventTopic
        from rules.flow_recorder import FlowEventRecorder
        from rules.rule_base import RuleRegistry

        cls.EventTopic = EventTopic
        cls.FlowEventRecorder = FlowEventRecorder
        cls.RuleRegistry = RuleRegistry

    def _emit_voice_events(
        self,
        bus: FakeEventBus,
        sentence_words: list,
        sentence_gap_sec: float = 1.0,
    ) -> list:
        events = process_transcribed_words(
            sentence_words, sentence_gap_sec=sentence_gap_sec
        )
        for event in events:
            if event.get("key_moment"):
                bus.publish(
                    self.EventTopic.VOICE_KEY_MOMENT,
                    event,
                    timestamp=event["localSec"],
                )
        return events

    def test_protected_prefix_hold_normal_comm_preemption_and_persist(self) -> None:
        """跨段保护词组装经词序提取驱动普通沟通同句应答与抢占并原子落盘."""
        bus = FakeEventBus()
        registry = self.RuleRegistry()
        registry.discover({"rules": {"normal_comm": True, "supervision": True}})
        for rule in registry._rules.values():
            rule.subscribe_events(bus)
            self.addCleanup(rule.reset)
        recorder = self.FlowEventRecorder(bus)

        assembler = SentenceAssembler(sentence_gap_sec=1.0, protected_hold_sec=2.0)
        self.assertEqual(assembler.push([{"start": 10.0, "end": 10.2, "word": "一"}]), [])
        self.assertEqual(assembler.tick(11.5), [])

        sealed_seg2 = assembler.push(
            [
                {"start": 10.0, "end": 10.2, "word": "一"},
                {"start": 11.4, "end": 11.7, "word": "回路"},
                {"start": 11.8, "end": 12.1, "word": "请讲"},
                {"start": 12.2, "end": 12.5, "word": "收到"},
            ]
        )
        self.assertEqual(sealed_seg2, [])
        sealed = assembler.tick(14.0)
        self.assertEqual(len(sealed), 1)

        with tempfile.TemporaryDirectory() as tmp:
            recorder.set_result_dir(tmp)

            emitted = self._emit_voice_events(bus, sealed[0])
            self.assertEqual(
                [item["key_moment"] for item in emitted],
                ["一回路", "请讲", "收到"],
            )

            self._emit_voice_events(
                bus,
                [
                    {"start": 20.0, "end": 20.3, "word": "二回路"},
                    {"start": 20.4, "end": 20.8, "word": "请讲"},
                ],
            )
            self._emit_voice_events(
                bus,
                [
                    {"start": 25.0, "end": 25.4, "word": "机组长"},
                    {"start": 25.5, "end": 25.9, "word": "请讲"},
                ],
            )
            self._emit_voice_events(
                bus,
                [{"start": 30.0, "end": 30.5, "word": "收到"}],
            )

            flow_path = os.path.join(tmp, "rules", "flow_events.json")
            self.assertTrue(os.path.isfile(flow_path))
            self.assertFalse(os.path.exists(f"{flow_path}.tmp"))
            with open(flow_path, encoding="utf-8") as file_obj:
                flows = json.load(file_obj)
            self.assertEqual(len(flows), 3)
            self.assertEqual(flows[0]["flow_start_sec"], 10.0)
            self.assertEqual(flows[0]["flow_end_sec"], 10.0)
            self.assertEqual(flows[0]["end_source"], "recv_ack")
            self.assertEqual(flows[1]["end_source"], "new_comm")
            self.assertEqual(flows[2]["end_source"], "recv_ack")

    def test_voice_corrections_drive_supervision_and_self_ticket(self) -> None:
        """语音纠错与设备码归一化经语音事件驱动监护绑定与自唱票状态机."""
        bus = FakeEventBus()
        registry = self.RuleRegistry()
        registry.discover(
            {
                "rules": {
                    "params": {
                        "supervision": {"bind_hold_sec": 4.0, "unbind_hold_sec": 3.0}
                    }
                }
            }
        )
        for rule in registry._rules.values():
            rule.subscribe_events(bus)
            self.addCleanup(rule.reset)
        recorder = self.FlowEventRecorder(bus)

        assembler = SentenceAssembler(sentence_gap_sec=1.0)
        assembler.push([{"start": 5.0, "end": 5.8, "word": "请调监控"}])
        sealed_req = assembler.tick(7.5)

        assembler.push(
            [{"start": 12.0, "end": 13.0, "word": "腰EAS零零幺PO"}]
        )
        sealed_ticket = assembler.tick(15.0)

        with tempfile.TemporaryDirectory() as tmp:
            recorder.set_result_dir(tmp)

            self._emit_voice_events(bus, sealed_req[0])
            bus.publish(
                self.EventTopic.TRACKER_PROXIMITY,
                {"localSec": 6.0, "operator": "ROAD1", "state": "监护中"},
                timestamp=6.0,
            )
            bus.publish(
                self.EventTopic.TRACKER_PROXIMITY,
                {"localSec": 16.5, "operator": "ROAD1", "state": "监护中"},
                timestamp=16.5,
            )
            bus.publish(
                self.EventTopic.BEHAVIOR_FINGER_SCREEN,
                {"localSec": 17.5},
                timestamp=17.5,
            )

            self_ticket = registry.get_rule("self_ticket")
            self_ticket._start_flow(12.0, "1EAS001PO")
            emitted_ticket = self._emit_voice_events(bus, sealed_ticket[0])
            self.assertEqual(emitted_ticket[0]["key_moment"], "1EAS001PO")
            ticket_flow = self_ticket.finalize()
            self.assertTrue(ticket_flow["code_read"])

            bus.publish(
                self.EventTopic.TRACKER_PROXIMITY,
                {"localSec": 20.0, "operator": "ROAD1", "state": "未监护"},
                timestamp=20.0,
            )
            bus.publish(
                self.EventTopic.TRACKER_PROXIMITY,
                {"localSec": 30.5, "operator": "ROAD1", "state": "未监护"},
                timestamp=30.5,
            )

            sup_ended = [
                event["data"]
                for event in bus.published
                if event["type"] == self.EventTopic.FLOW_ENDED
                and event["data"].get("flow_type") == "supervision"
            ]
            self.assertEqual(len(sup_ended), 1)
            self.assertTrue(sup_ended[0]["is_supervised"])

            flow_path = os.path.join(tmp, "rules", "flow_events.json")
            with open(flow_path, encoding="utf-8") as file_obj:
                flows = json.load(file_obj)
            by_type = {item["flow_type"]: item for item in flows}
            self.assertEqual(by_type["self_ticket"]["device_code"], "1EAS001PO")
            self.assertTrue(
                by_type["supervision"]["content_checklist"]["finger_screen"]
            )
