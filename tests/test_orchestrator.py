"""应用编排层（orchestrator）单元测试."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from orchestrator.cuda_env import clear_ld_library_path, setup_nvidia_ld_library_path
from orchestrator.pipeline_manager import PipelineOrchestrator, build_arg_parser, expected_sources
from tests.helpers import FakeEventBus, FakeRedis, ensure_fastapi_stub, ensure_redis_stub


class _FakeProcess:
    """模拟 multiprocessing.Process 的轻量进程替身."""

    def __init__(
        self,
        target=None,
        args=(),
        name: str = "",
        daemon: bool = False,
        *,
        ignore_terminate: bool = False,
    ) -> None:
        self.target = target
        self.args = args
        self.name = name
        self.daemon = daemon
        self.ignore_terminate = ignore_terminate
        self.started = False
        self.terminated = False
        self.killed = False
        self.alive = True
        self.joined = False

    def start(self) -> None:
        self.started = True

    def is_alive(self) -> bool:
        return self.alive

    def terminate(self) -> None:
        self.terminated = True
        if not self.ignore_terminate:
            self.alive = False

    def kill(self) -> None:
        self.killed = True
        self.alive = False

    def join(self, timeout: float | None = None) -> None:
        del timeout
        self.joined = True


class TestOrchestratorHelpers(unittest.TestCase):
    """编排辅助函数、CLI 解析与 CUDA 环境工具测试."""

    def test_expected_sources_derivation(self) -> None:
        """gaze 仅在 tracker 同时启用时计入 expected_sources."""
        full_config = {
            "modules": {
                "voice": True,
                "behavior": True,
                "tracker": True,
                "gaze": True,
                "identity": True,
            }
        }
        self.assertEqual(expected_sources(full_config), {"voice", "behavior", "tracking", "gaze", "identity"})

        no_tracker_config = {"modules": {"voice": True, "tracker": False, "gaze": True}}
        self.assertEqual(expected_sources(no_tracker_config), {"voice"})

    def test_arg_parser_and_cuda_env(self) -> None:
        """CLI 参数解析与 LD_LIBRARY_PATH 清理逻辑正确."""
        parser = build_arg_parser()
        parsed = parser.parse_args(["--gpu", "1", "--port", "5050", "--redis-db", "3", "--config", "custom.yaml"])
        self.assertEqual(parsed.gpu, "1")
        self.assertEqual(parsed.port, 5050)
        self.assertEqual(parsed.redis_db, 3)
        self.assertEqual(parsed.config, "custom.yaml")

        with patch.dict(os.environ, {"LD_LIBRARY_PATH": "/tmp/nv"}, clear=False):
            clear_ld_library_path()
            self.assertNotIn("LD_LIBRARY_PATH", os.environ)
        setup_nvidia_ld_library_path()


class TestPipelineOrchestrator(unittest.TestCase):
    """PipelineOrchestrator 启动、停止、Redis 清理与收尾闭环测试."""

    def test_orchestrator_lifecycle_start_stop_and_done(self) -> None:
        """pipeline.start 按开关拉起子进程, done 信号触发保存、停进程与前缀清库."""
        ensure_redis_stub()
        ensure_fastapi_stub()

        with tempfile.TemporaryDirectory() as temp_dir:
            fake_redis = FakeRedis(decode_responses=True)
            fake_redis.hashes["inference:progress"]["voice.voice"] = "1.0"
            fake_redis.hashes["module:state"]["active"] = "1"
            fake_redis.strings["pipeline:start_signal"] = "100.0"
            fake_redis.strings["unrelated:keep"] = "stay"

            event_bus_middleware = FakeEventBus()
            reset_calls: list[str] = []
            pushed_batches: list[object] = []
            stopped_flags: list[bool] = []
            started_flags: list[bool] = []
            flushed_sync: list[bool] = []
            saved_rules_dirs: list[str] = []
            finalized_eval: list[bool] = []

            fake_sync_middleware = SimpleNamespace(
                reset=lambda: reset_calls.append("sync"),
                flush_remaining=lambda: flushed_sync.append(True),
                push_display=lambda event_type, payload: pushed_batches.append((event_type, payload)),
            )
            fake_ws_handler = SimpleNamespace(
                clear_vis_cache=lambda: reset_calls.append("vis_cache"),
                push_text=lambda payload: pushed_batches.append(("ws_text", payload)),
                push=lambda batch: pushed_batches.append(batch),
                get_playback_sec=lambda: 12.0,
            )
            fake_vis_forwarder = SimpleNamespace(
                stop=lambda: stopped_flags.append(True),
                start=lambda: started_flags.append(True),
            )
            fake_app = SimpleNamespace(
                state=SimpleNamespace(
                    ws_handler=fake_ws_handler,
                    vis_forwarder=fake_vis_forwarder,
                    pipeline_state={"status": "running"},
                )
            )
            fake_recorder = SimpleNamespace(
                reset=lambda: reset_calls.append("recorder"),
                set_result_dir=lambda path: reset_calls.append(f"rec_dir:{path}"),
            )
            fake_registry = SimpleNamespace(
                rules={"supervision": SimpleNamespace(reset=lambda: reset_calls.append("rule_reset"))},
                save_all_results=lambda path: saved_rules_dirs.append(path),
            )
            fake_evaluator = SimpleNamespace(
                reset=lambda: reset_calls.append("eval_reset"),
                set_result_dir=lambda path: reset_calls.append(f"eval_dir:{path}"),
                finalize=lambda: finalized_eval.append(True),
            )
            spawned: list[_FakeProcess] = []

            def _process_factory(**kwargs) -> _FakeProcess:
                proc = _FakeProcess(**kwargs)
                spawned.append(proc)
                return proc

            config_dict = {
                "fps": 30.0,
                "modules": {"voice": True, "tracker": True, "behavior": False, "identity": True},
                "identity": {"embedded": True},
                "rules": {"supervision": True},
                "videos": {"front": "front.mpg", "pop": "pop.mpg"},
            }
            paths_dict = {
                "base_dir": temp_dir,
                "data_root": temp_dir,
                "model_root": temp_dir,
                "result_root": temp_dir,
            }
            orchestrator = PipelineOrchestrator(
                config_dict=config_dict,
                paths_dict=paths_dict,
                event_bus_middleware=event_bus_middleware,
                inference_sync_middleware=fake_sync_middleware,
                registry=fake_registry,
                flow_recorder=fake_recorder,
                flow_evaluator=fake_evaluator,
                app=fake_app,
                initial_result_dir=temp_dir,
                redis_factory=lambda: fake_redis,
                process_factory=_process_factory,
            )

            orchestrator.on_pipeline_start({"data": {"run_id": "run_001"}})
            self.assertEqual([proc.name for proc in spawned], ["voice", "tracker"])
            self.assertTrue(all(proc.started for proc in spawned))
            self.assertEqual(fake_redis.flushed_count, 1)
            self.assertTrue(started_flags)

            orchestrator.push_direct("segment_report", {"localSec": 5.0, "tag": "eval", "data": {"score": 9}})
            self.assertEqual(pushed_batches[-1][0], "ws_text")

            orchestrator.push_sync("flow_start", {"localSec": 5.0})
            self.assertEqual(pushed_batches[-1][0], "flow_start")

            fake_redis.hashes["inference:progress"]["voice.voice"] = "30.0"
            fake_redis.strings["unrelated:keep"] = "stay"
            orchestrator.handle_inference_event({"source": "done"})

            self.assertEqual(fake_app.state.pipeline_state["status"], "idle")
            self.assertEqual(saved_rules_dirs, [str(Path(temp_dir) / "run_001")])
            self.assertEqual(finalized_eval, [True])
            self.assertEqual(flushed_sync, [True])
            self.assertTrue(all(proc.terminated and proc.joined for proc in spawned))
            self.assertNotIn("inference:progress", fake_redis.hashes)
            self.assertEqual(fake_redis.strings.get("unrelated:keep"), "stay")
            self.assertIsNone(orchestrator._active_processes or None)

    def test_stop_pipeline_processes_sigkill_fallback_and_eval_cancel(self) -> None:
        """忽略 SIGTERM 的子进程回退至 kill(), 主动停机取消评估而 done 收尾不重置."""
        ensure_redis_stub()
        ensure_fastapi_stub()

        with tempfile.TemporaryDirectory() as temp_dir:
            fake_redis = FakeRedis(decode_responses=True)
            event_bus_middleware = FakeEventBus()
            reset_calls: list[str] = []
            finalize_calls: list[bool] = []
            spawned: list[_FakeProcess] = []

            fake_sync_middleware = SimpleNamespace(
                reset=lambda: None,
                flush_remaining=lambda: None,
                push_display=lambda event_type, payload: None,
            )
            fake_ws_handler = SimpleNamespace(
                clear_vis_cache=lambda: None,
                push_text=lambda payload: None,
                push=lambda batch: None,
                get_playback_sec=lambda: 0.0,
            )
            fake_app = SimpleNamespace(
                state=SimpleNamespace(
                    ws_handler=fake_ws_handler,
                    vis_forwarder=SimpleNamespace(stop=lambda: None, start=lambda: None),
                    pipeline_state={"status": "running"},
                )
            )
            fake_recorder = SimpleNamespace(reset=lambda: None, set_result_dir=lambda path: None)
            fake_registry = SimpleNamespace(rules={}, save_all_results=lambda path: None)
            fake_evaluator = SimpleNamespace(
                reset=lambda: reset_calls.append("reset"),
                set_result_dir=lambda path: None,
                finalize=lambda: finalize_calls.append(True),
            )

            def _stubborn_process_factory(**kwargs) -> _FakeProcess:
                proc = _FakeProcess(ignore_terminate=kwargs.get("name") == "tracker", **kwargs)
                spawned.append(proc)
                return proc

            orchestrator = PipelineOrchestrator(
                config_dict={
                    "fps": 30.0,
                    "modules": {"voice": True, "tracker": True, "behavior": False, "identity": False},
                    "videos": {"front": "front.mpg", "pop": "pop.mpg"},
                },
                paths_dict={
                    "base_dir": temp_dir,
                    "data_root": temp_dir,
                    "model_root": temp_dir,
                    "result_root": temp_dir,
                },
                event_bus_middleware=event_bus_middleware,
                inference_sync_middleware=fake_sync_middleware,
                registry=fake_registry,
                flow_recorder=fake_recorder,
                flow_evaluator=fake_evaluator,
                app=fake_app,
                initial_result_dir=temp_dir,
                redis_factory=lambda: fake_redis,
                process_factory=_stubborn_process_factory,
            )

            orchestrator.on_pipeline_start({"data": {"run_id": "run_stop"}})
            reset_calls.clear()

            stopped_count = orchestrator.stop_pipeline_processes()
            self.assertEqual(stopped_count, 2)
            self.assertEqual(reset_calls, ["reset"])
            tracker_proc = next(proc for proc in spawned if proc.name == "tracker")
            voice_proc = next(proc for proc in spawned if proc.name == "voice")
            self.assertTrue(tracker_proc.terminated and tracker_proc.killed and not tracker_proc.alive)
            self.assertTrue(voice_proc.terminated and not voice_proc.killed)

            spawned.clear()
            reset_calls.clear()
            orchestrator.on_pipeline_start({"data": {"run_id": "run_done"}})
            reset_calls.clear()
            orchestrator.handle_inference_event({"source": "done"})
            self.assertEqual(finalize_calls, [True])
            self.assertEqual(reset_calls, [])


if __name__ == "__main__":
    unittest.main()
