"""基于多模态 JSON 结果文件回放的异步对齐、规程联动与 WS 推送集成测试."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from runtime.inference_stream import InferenceStreamMiddleware
from tests.helpers import (
    AsyncLoopRunner,
    FakeEventBus,
    FakeRedis,
    FakeWebSocket,
    ensure_fastapi_stub,
    ensure_redis_stub,
)


class TestFileReplayAlignmentIntegration(unittest.TestCase):
    """读取多模态 JSON 文件回放：验证跨源异步对齐水位、规程落盘与 WS 全量投递."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        ensure_fastapi_stub()
        from interfaces.ws_handler import WSHandler
        from rules.flow_recorder import FlowEventRecorder
        from rules.rule_base import RuleRegistry
        from runtime.event_bus import EventTopic
        from runtime.inference_sync import InferenceSyncMiddleware

        cls.EventTopic = EventTopic
        cls.InferenceSyncMiddleware = InferenceSyncMiddleware
        cls.FlowEventRecorder = FlowEventRecorder
        cls.RuleRegistry = RuleRegistry
        cls.WSHandler = WSHandler

    def test_multimodal_json_files_replay_alignment_rules_and_ws_push(
        self,
    ) -> None:
        """先写入超前语音 JSON 仍受最慢视觉水位约束不泄露，收尾全部按序到齐且规程落盘一致."""
        import infra.redis_conn

        with tempfile.TemporaryDirectory() as tmp:
            for sub in ("voice", "tracker", "gaze", "behavior", "rules"):
                os.makedirs(os.path.join(tmp, sub), exist_ok=True)

            voice_file = os.path.join(tmp, "voice", "voice_key_moments.json")
            tracker_file = os.path.join(tmp, "tracker", "tracker_key_moments.json")
            gaze_file = os.path.join(tmp, "gaze", "gaze_key_moments.json")
            behavior_file = os.path.join(tmp, "behavior", "behavior_key_moments.json")

            with open(voice_file, "w", encoding="utf-8") as file_obj:
                json.dump(
                    [
                        {
                            "localSec": 10.0,
                            "key_moment": "一回路",
                            "keys": ["一回路"],
                            "text": "一回路",
                        },
                        {
                            "localSec": 10.5,
                            "key_moment": "请讲",
                            "keys": ["请讲"],
                            "text": "请讲",
                        },
                        {
                            "localSec": 12.0,
                            "key_moment": "收到",
                            "keys": ["收到"],
                            "text": "收到",
                        },
                        {
                            "localSec": 20.0,
                            "key_moment": "信息通报",
                            "keys": ["信息通报"],
                            "text": "信息通报",
                        },
                        {
                            "localSec": 25.0,
                            "key_moment": "通报完毕",
                            "keys": ["通报完毕"],
                            "text": "通报完毕",
                        },
                    ],
                    file_obj,
                    ensure_ascii=False,
                )

            with open(tracker_file, "w", encoding="utf-8") as file_obj:
                json.dump(
                    [
                        {"localSec": 10.0, "key_moment": "headcount_ok", "count": 2},
                        {"localSec": 22.0, "key_moment": "headcount_ok", "count": 2},
                    ],
                    file_obj,
                    ensure_ascii=False,
                )

            with open(gaze_file, "w", encoding="utf-8") as file_obj:
                json.dump(
                    [
                        {
                            "localSec": 22.0,
                            "key_moment": "attention",
                            "has_turned": True,
                        },
                        {
                            "localSec": 30.0,
                            "key_moment": "gaze_alert",
                            "away_duration": 65.0,
                            "heads_count": 2,
                        },
                    ],
                    file_obj,
                    ensure_ascii=False,
                )

            with open(behavior_file, "w", encoding="utf-8") as file_obj:
                json.dump(
                    [{"localSec": 18.5, "key_moment": "举手", "identity": "ROAD1"}],
                    file_obj,
                    ensure_ascii=False,
                )

            with open(voice_file, encoding="utf-8") as file_obj:
                voice_records = json.load(file_obj)
            with open(tracker_file, encoding="utf-8") as file_obj:
                tracker_records = json.load(file_obj)
            with open(gaze_file, encoding="utf-8") as file_obj:
                gaze_records = json.load(file_obj)
            with open(behavior_file, encoding="utf-8") as file_obj:
                behavior_records = json.load(file_obj)

            fake_redis = FakeRedis(decode_responses=True)
            bus = FakeEventBus()
            recorder = self.FlowEventRecorder(bus)
            recorder.set_result_dir(tmp)
            registry = self.RuleRegistry()
            registry.discover(
                {
                    "rules": {
                        "params": {
                            "personnel_status": {
                                "gaze_away_sec": 60.0,
                                "no_people_sec": 10.0,
                            }
                        }
                    }
                }
            )
            for rule in registry._rules.values():
                rule.subscribe_events(bus)
                self.addCleanup(rule.reset)
            self.addCleanup(recorder.reset)

            with (
                patch.object(infra.redis_conn, "get_redis_client", return_value=fake_redis),
                AsyncLoopRunner() as runner,
            ):
                ws_handler = self.WSHandler()
                ws_handler.set_event_loop(runner.loop)
                client = FakeWebSocket()
                runner.run(ws_handler.connect(client))

                sync_middleware = self.InferenceSyncMiddleware(
                    expected_sources={"voice", "tracking", "gaze", "behavior"},
                    total_sec=40.0,
                    event_bus_middleware=bus,
                )
                sync_middleware.set_push_callback(ws_handler.push)
                stream_middleware = InferenceStreamMiddleware(fps=30.0)

                for item in voice_records:
                    stream_middleware.push_display(
                        "voice",
                        {"localSec": item["localSec"], "data": item},
                    )
                stream_middleware.update_module_time("voice", 32.0)

                for item in [r for r in voice_records if r["localSec"] <= 11.0]:
                    bus.publish(
                        self.EventTopic.VOICE_KEY_MOMENT,
                        item,
                        timestamp=item["localSec"],
                    )
                stream_middleware.update_module_time("tracking", 11.0)
                stream_middleware.update_module_time("gaze", 11.0)
                stream_middleware.update_module_time("behavior", 11.0)
                sync_middleware._try_finish_or_push(sync_middleware._compute_global_sec())

                self.assertTrue(client.wait_for(lambda: len(client.sent_texts) >= 2, timeout=3.0))
                first_batch = json.loads(client.sent_texts[1])
                self.assertEqual(first_batch["globalSec"], 11.0)
                self.assertEqual(
                    [ev["localSec"] for ev in first_batch["voice"]],
                    [10.0, 10.5],
                )

                for item in behavior_records:
                    stream_middleware.push_display(
                        "behavior",
                        {"localSec": item["localSec"], "data": item},
                    )
                    bus.publish(
                        self.EventTopic.BEHAVIOR_HAND_RAISED,
                        item,
                        timestamp=item["localSec"],
                    )
                for item in [r for r in voice_records if 11.0 < r["localSec"] <= 22.0]:
                    bus.publish(
                        self.EventTopic.VOICE_KEY_MOMENT,
                        item,
                        timestamp=item["localSec"],
                    )
                for item in gaze_records:
                    if item["localSec"] <= 22.0:
                        stream_middleware.push_display(
                            "gaze",
                            {"localSec": item["localSec"], "data": item},
                        )
                        bus.publish(
                            self.EventTopic.GAZE_ATTENTION,
                            item,
                            timestamp=item["localSec"],
                        )
                for item in tracker_records:
                    stream_middleware.push_display(
                        "tracking",
                        {"localSec": item["localSec"], "data": item},
                    )
                    bus.publish(
                        self.EventTopic.TRACKER_HEADCOUNT,
                        item,
                        timestamp=item["localSec"],
                    )

                stream_middleware.update_module_time("tracking", 22.0)
                stream_middleware.update_module_time("gaze", 22.0)
                stream_middleware.update_module_time("behavior", 22.0)
                sync_middleware._try_finish_or_push(sync_middleware._compute_global_sec())

                for item in [r for r in voice_records if r["localSec"] > 22.0]:
                    bus.publish(
                        self.EventTopic.VOICE_KEY_MOMENT,
                        item,
                        timestamp=item["localSec"],
                    )
                for item in [r for r in gaze_records if r["localSec"] > 22.0]:
                    stream_middleware.push_display(
                        "gaze",
                        {"localSec": item["localSec"], "data": item},
                    )
                    bus.publish(
                        self.EventTopic.GAZE_ALERT,
                        item,
                        timestamp=item["localSec"],
                    )

                stream_middleware.update_module_time("tracking", 35.0)
                stream_middleware.update_module_time("gaze", 35.0)
                stream_middleware.update_module_time("behavior", 35.0)
                stream_middleware.mark_owned_done({"voice", "tracking", "gaze", "behavior"}, default_sec=35.0)
                sync_middleware._try_finish_or_push(sync_middleware._compute_global_sec())

                self.assertTrue(
                    client.wait_for(
                        lambda: any(json.loads(msg).get("source") == "done" for msg in client.sent_texts),
                        timeout=3.0,
                    )
                )

            registry.save_all_results(tmp)

            ws_payloads = [json.loads(msg) for msg in client.sent_texts[1:]]
            self.assertEqual(ws_payloads[-1], {"source": "done"})
            batches = [msg for msg in ws_payloads if "globalSec" in msg]
            for batch in batches:
                cutoff = batch["globalSec"]
                for key, items in batch.items():
                    if key in ("globalSec", "totalDuration", "sourceTimes"):
                        continue
                    for event_item in items:
                        self.assertLessEqual(event_item["localSec"], cutoff)

            delivered_voice_secs = [
                event_item["localSec"] for batch in batches for event_item in batch.get("voice", [])
            ]
            self.assertEqual(
                delivered_voice_secs,
                [item["localSec"] for item in voice_records],
            )
            delivered_flow_starts = [
                event_item["data"]["flow_type"] for batch in batches for event_item in batch.get("flow_start", [])
            ]
            delivered_flow_ends = [
                event_item["data"]["flow_type"] for batch in batches for event_item in batch.get("flow_end", [])
            ]
            self.assertEqual(delivered_flow_starts, ["normal_comm", "info_notice"])
            self.assertEqual(delivered_flow_ends, ["normal_comm", "info_notice"])

            with open(
                os.path.join(tmp, "rules", "flow_events.json"),
                encoding="utf-8",
            ) as file_obj:
                flow_events = json.load(file_obj)
            with open(
                os.path.join(tmp, "rules", "personnel_status_violations.json"),
                encoding="utf-8",
            ) as file_obj:
                violations_doc = json.load(file_obj)

            self.assertEqual(
                [(f["flow_type"], f["flow_start_sec"], f["flow_end_sec"]) for f in flow_events],
                [
                    ("normal_comm", 10.5, 12.0),
                    ("info_notice", 20.0, 25.0),
                ],
            )
            self.assertEqual(violations_doc["count"], 1)
            self.assertEqual(violations_doc["violations"][0]["event"], "PANEL_VIOLATION")


if __name__ == "__main__":
    unittest.main()
