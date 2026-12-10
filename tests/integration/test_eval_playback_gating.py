"""真实落盘证据抽取 -> 评估播放门控 -> WebSocket 直推全链路集成测试."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from core.base_storage import BaseStorage
from core.path_manager import PathConfig
from tests.helpers import (
    AsyncLoopRunner,
    FakeEventBus,
    FakeRedis,
    FakeWebSocket,
    ensure_fastapi_stub,
    ensure_redis_stub,
)


class TestEvalPlaybackGatingIntegration(unittest.TestCase):
    """落盘 JSON 证据 -> FlowDataExtractor -> FlowEvaluationManager -> WSHandler 直推集成测试."""

    @classmethod
    def setUpClass(cls) -> None:
        ensure_redis_stub()
        ensure_fastapi_stub()
        from core.event_bus import EventTopic
        from evaluation.flow_evaluation_manager import FlowEvaluationManager
        from modules.behavior.storage_behavior import BehaviorStorage
        from modules.gaze.storage_gaze import GazeStorage
        from modules.voice.storage_voice import VoiceStorage
        from web.ws_handler import WSHandler

        cls.EventTopic = EventTopic
        cls.FlowEvaluationManager = FlowEvaluationManager
        cls.BehaviorStorage = BehaviorStorage
        cls.GazeStorage = GazeStorage
        cls.VoiceStorage = VoiceStorage
        cls.WSHandler = WSHandler

    def test_flow_eval_reads_real_json_files_gates_by_playback_and_persists_reports(
        self,
    ) -> None:
        """真实落盘四模态文件经抽取后受播放时钟门控，到位即流式直推 WS 并持久化报告."""
        fake_redis = FakeRedis(decode_responses=True)
        fake_redis.hset("inference:progress", "voice.voice", "25.0")
        fake_redis.hset("inference:progress", "tracker.tracking", "25.0")
        fake_redis.hset("inference:progress", "tracker.gaze", "25.0")
        fake_redis.hset("inference:progress", "behavior.video_pop", "25.0")

        with tempfile.TemporaryDirectory() as tmp:
            paths = PathConfig.from_config(
                {"paths": {"result_root": tmp}}, base_dir=tmp
            )
            run_id = "eval_gate_run"
            result_dir = str(paths.get_result_dir(run_id))

            self.VoiceStorage(paths).save_results(
                run_id,
                [
                    {"localSec": 5.0, "text": "窗外前置", "key_moment": "窗外"},
                    {
                        "localSec": 10.5,
                        "text": "请求监护一回路",
                        "key_moment": "请求监护",
                    },
                    {"localSec": 26.0, "text": "窗外后置", "key_moment": "窗外"},
                ],
            )
            BaseStorage(paths, "tracker")._save_json_atomic(
                "tracker_key_moments.json",
                run_id,
                [
                    {"localSec": 8.0, "key_moment": "未到位", "source": "tracker"},
                    {"localSec": 12.0, "key_moment": "监护员到位", "source": "tracker"},
                ],
            )
            self.GazeStorage(paths).save_key_moments(
                run_id,
                [
                    {"localSec": 15.0, "key_moment": "主视线关注盘面"},
                    {"localSec": 23.0, "key_moment": "窗外偏移"},
                ],
            )
            self.BehaviorStorage(paths).merge_events(
                run_id,
                [
                    {"localSec": 14.0, "key_moment": "手指屏幕", "source": "behavior"},
                    {"localSec": 21.0, "key_moment": "窗外动作", "source": "behavior"},
                ],
            )

            bus = FakeEventBus()
            eval_entered = threading.Event()

            def _stub_evaluate(
                flow_data: dict,
                stream_callback=None,
                total_flows: int = 0,
            ) -> dict:
                del total_flows
                eval_entered.set()
                chunks = ["<think>核查四模态证据完毕</think>", "总分: 9分/10分"]
                for chunk in chunks:
                    if stream_callback:
                        stream_callback(chunk)
                return {
                    "flow_type": flow_data.get("flow_type", "supervision"),
                    "score": 9,
                    "report_text": "\n".join(chunks),
                    "prompt": f"prompt_for_{flow_data.get('flow_id')}",
                }

            with AsyncLoopRunner() as runner, patch(
                "redis.Redis", return_value=fake_redis
            ), patch(
                "evaluation.flow_data_extractor.time.sleep", return_value=None
            ):
                ws_handler = self.WSHandler()
                ws_handler.set_event_loop(runner.loop)
                client = FakeWebSocket()
                runner.run(ws_handler.connect(client))
                ws_handler.update_playback_sec(15.0)

                synced = []

                def _push_sync(event_type: str, data: dict) -> None:
                    synced.append((event_type, data))

                def _push_direct(event_type: str, data: dict) -> None:
                    ws_handler.push_text(
                        {
                            "source": event_type,
                            "localSec": data.get("localSec"),
                            "tag": data.get("tag"),
                            "data": data.get("data"),
                        }
                    )

                manager = self.FlowEvaluationManager(
                    event_bus=bus,
                    result_dir=result_dir,
                    fps=30.0,
                    model_path="models/evaluation/Qwen3-8B",
                    sync_fn=_push_sync,
                    direct_fn=_push_direct,
                    get_playback_sec_fn=ws_handler.get_playback_sec,
                )
                manager._qwen_evaluator.evaluate = _stub_evaluate

                bus.publish(
                    self.EventTopic.FLOW_STARTED,
                    {
                        "flow_id": 1,
                        "flow_type": "supervision",
                        "flow_start_sec": 10.0,
                        "start_source": "voice",
                    },
                    timestamp=10.0,
                )
                bus.publish(
                    self.EventTopic.FLOW_ENDED,
                    {
                        "flow_id": 1,
                        "flow_type": "supervision",
                        "flow_start_sec": 10.0,
                        "flow_end_sec": 20.0,
                        "flow_continue_sec": 10.0,
                        "end_source": "unbind",
                        "content_checklist": {"request": True, "bound": True},
                    },
                    timestamp=20.0,
                )

                self.assertTrue(eval_entered.wait(timeout=3.0))
                time.sleep(0.25)
                pre_release_sources = [
                    json.loads(msg).get("source") for msg in client.sent_texts
                ]
                self.assertNotIn("segment_report_stream", pre_release_sources)
                self.assertNotIn("segment_report", pre_release_sources)

                ws_handler.update_playback_sec(19.6)
                self.assertTrue(
                    client.wait_for(
                        lambda: any(
                            json.loads(msg).get("source") == "segment_report"
                            for msg in client.sent_texts
                        ),
                        timeout=3.0,
                    )
                )
                manager.finalize()

            ws_msgs = [json.loads(msg) for msg in client.sent_texts[1:]]
            self.assertEqual(
                [msg["source"] for msg in ws_msgs],
                [
                    "segment_report_stream",
                    "segment_report_stream",
                    "segment_report",
                ],
            )
            self.assertEqual(
                ws_msgs[0]["data"]["chunk"], "<think>核查四模态证据完毕</think>"
            )
            self.assertEqual(ws_msgs[1]["data"]["chunk"], "总分: 9分/10分")
            self.assertEqual(ws_msgs[2]["data"]["score"], 9)
            self.assertEqual(ws_msgs[2]["data"]["flow_continue_sec"], 10.0)
            self.assertEqual([item[0] for item in synced], ["flow_start", "flow_end"])

            extracted_path = os.path.join(
                result_dir, "evaluation", "extracted_supervision_1.json"
            )
            with open(extracted_path, encoding="utf-8") as file_obj:
                extracted = json.load(file_obj)
            self.assertEqual(len(extracted["voice_events"]), 1)
            self.assertEqual(extracted["voice_events"][0]["localSec"], 10.5)
            self.assertEqual(len(extracted["tracker_events"]), 1)
            self.assertEqual(extracted["tracker_events"][0]["localSec"], 12.0)
            self.assertEqual(len(extracted["gaze_events"]), 1)
            self.assertEqual(extracted["gaze_events"][0]["localSec"], 15.0)
            self.assertEqual(len(extracted["behavior_events"]), 1)
            self.assertEqual(extracted["behavior_events"][0]["localSec"], 14.0)

            qwen_detail_path = os.path.join(
                result_dir, "qwen", "qwen_response_supervision_1.json"
            )
            qwen_summary_path = os.path.join(
                result_dir, "qwen", "Qwen_segment_reports.json"
            )
            with open(qwen_detail_path, encoding="utf-8") as file_obj:
                detail = json.load(file_obj)
            with open(qwen_summary_path, encoding="utf-8") as file_obj:
                summary = json.load(file_obj)
            self.assertEqual(detail["score"], 9)
            self.assertEqual(detail["flow_data"]["flow_id"], 1)
            self.assertEqual(len(summary), 1)
            self.assertEqual(summary[0]["score"], 9)


if __name__ == "__main__":
    unittest.main()
