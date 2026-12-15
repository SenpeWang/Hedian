"""应用编排与子进程生命周期管理器."""

from __future__ import annotations

import argparse
import importlib
import multiprocessing
import os
import threading
import time
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import redis

from infra.config_manager import ConfigManager
from infra.logger import add_root_file_handler, redirect_file_logger, setup_logger
from infra.path_manager import PathConfig
from orchestrator.cuda_env import clear_ld_library_path

DEFAULT_REDIS_HOST = "localhost"
DEFAULT_REDIS_PORT = 6379
DEFAULT_REDIS_DB = 0
_RESULT_SUBDIRS: tuple[str, ...] = ("voice", "tracker", "gaze", "behavior", "identity", "qwen", "evaluation")

logger = setup_logger("orchestrator")


def expected_sources(config_dict: dict[str, Any]) -> set[str]:
    """按本轮启用的模块推导参与对齐的 source 集合.

    gaze 内嵌于 tracker 进程（无独立子进程），故仅在 tracker 启用时才计入。

    Args:
        config_dict: 完整配置字典, 读取其中 "modules" 开关.

    Returns:
        参与 global_sec 对齐与流水线 done 判定的 source 名称集合.
    """
    modules_config = config_dict.get("modules", {})
    sources: set[str] = set()
    if modules_config.get("voice", False):
        sources.add("voice")
    if modules_config.get("behavior", False):
        sources.add("behavior")
    if modules_config.get("tracker", False):
        sources.add("tracking")
        if modules_config.get("gaze", False):
            sources.add("gaze")
    if modules_config.get("identity", False):
        sources.add("identity")
    return sources


def probe_video_fps(video_path: str, fallback_fps: float) -> float:
    """探测单个视频文件的帧率，失败时回退至默认帧率.

    Args:
        video_path: 视频文件路径.
        fallback_fps: 回退帧率.

    Returns:
        有效帧率.
    """
    if not video_path:
        return fallback_fps
    try:
        cv2_mod = importlib.import_module("cv2")
        capture = cv2_mod.VideoCapture(video_path)
        detected_fps = capture.get(cv2_mod.CAP_PROP_FPS) or fallback_fps
        capture.release()
        return float(detected_fps)
    except Exception:
        return fallback_fps


def probe_video_duration_sec(config_dict: dict[str, Any]) -> float:
    """探测配置中所有输入视频的最大时长（秒）.

    Args:
        config_dict: 完整配置字典.

    Returns:
        最大视频总时长（秒），不可读取时返回 0.0.
    """
    max_duration_sec = 0.0
    try:
        cv2_mod = importlib.import_module("cv2")
        video_paths: list[str] = []
        for view_key in ("front", "pop"):
            view_video = config_dict.get("videos", {}).get(view_key)
            if view_video:
                video_paths.append(view_video)

        for video_path in video_paths:
            capture = cv2_mod.VideoCapture(video_path)
            total_frames = int(capture.get(cv2_mod.CAP_PROP_FRAME_COUNT))
            video_fps = capture.get(cv2_mod.CAP_PROP_FPS) or config_dict.get("fps", 30.0)
            if total_frames > 0 and video_fps > 0:
                total_sec = total_frames / video_fps
                max_duration_sec = max(max_duration_sec, total_sec)
                logger.info(f"视频 {video_path}: {total_frames}帧@{video_fps:.1f}fps, 时长 {total_sec:.2f}s")
            capture.release()
        logger.info(f"读取视频时长完成（取最大）: {max_duration_sec:.2f}s")
    except Exception as probe_error:
        logger.error(f"读取视频时长失败: {probe_error}", exc_info=True)
    return max_duration_sec


def _build_paths_config(paths_dict: dict[str, str]) -> PathConfig:
    """从可序列化字典构造 PathConfig 实例."""
    return PathConfig(
        base_dir=Path(paths_dict["base_dir"]),
        data_root=Path(paths_dict["data_root"]),
        model_root=Path(paths_dict["model_root"]),
        result_root=Path(paths_dict["result_root"]),
    )


def _run_module_process(
    module_name: str,
    module_factory: Callable[..., Any],
    config_dict: dict[str, Any],
    paths_dict: dict[str, str],
    video_path: str,
    run_id: str,
    *,
    env_setup: Callable[[], None] | None = None,
) -> None:
    """感知模块子进程通用运行模板（单次推理完成后自动退出释放 VRAM）.

    Args:
        module_name: 模块名, 用于读取 gpu_map 与日志标识.
        module_factory: 感知模块构造函数(如 VoiceModule).
        config_dict: 完整配置字典.
        paths_dict: 可序列化的路径配置字典.
        video_path: 待推理视频路径.
        run_id: 本轮运行标识.
        env_setup: 可选的环境变量修正回调, 在导入模块前执行.
    """
    os.environ["CUDA_VISIBLE_DEVICES"] = str(
        config_dict.get("gpu_map", {}).get(module_name, config_dict.get("gpu_default", "0"))
    )
    torch_mod = importlib.import_module("torch")
    if not torch_mod.cuda.is_available():
        raise RuntimeError(
            f"[{module_name}] CUDA 初始化失败(CUDA_VISIBLE_DEVICES="
            f"{os.environ['CUDA_VISIBLE_DEVICES']}), "
            "按约定禁止 CPU 回退, 拒绝启动"
        )

    from runtime.event_bus import EventBusMiddleware
    from runtime.inference_stream import InferenceStreamMiddleware

    redis_host = str(config_dict.get("redis_host", DEFAULT_REDIS_HOST))
    redis_port = int(config_dict.get("redis_port", DEFAULT_REDIS_PORT))
    redis_db = int(config_dict.get("redis_db", DEFAULT_REDIS_DB))

    if env_setup:
        env_setup()

    log_file = config_dict.get("_log_file")
    if log_file:
        add_root_file_handler(log_file)

    proc_logger = setup_logger(f"process.{module_name}")
    proc_logger.info(f"{module_name} 进程启动，run_id={run_id}")

    parent_pid = os.getppid()

    def _exit_on_parent_death() -> None:
        """父进程消失后立即终止本进程."""
        while True:
            time.sleep(5.0)
            if os.getppid() != parent_pid:
                proc_logger.warning(f"{module_name} 检测到父进程已退出，立即终止自身")
                os._exit(0)

    threading.Thread(target=_exit_on_parent_death, daemon=True).start()

    paths = _build_paths_config(paths_dict)
    active_result_dir = str(paths.get_result_dir(run_id))
    for sub in _RESULT_SUBDIRS:
        os.makedirs(os.path.join(active_result_dir, sub), exist_ok=True)

    redirect_file_logger(os.path.join(active_result_dir, "run.log"))

    event_bus_middleware = EventBusMiddleware(
        redis_host=redis_host,
        redis_port=redis_port,
        redis_db=redis_db,
        consumer_name=f"{module_name}_process",
    )
    inference_stream_middleware = InferenceStreamMiddleware(
        fps=config_dict.get("fps", 30.0),
        redis_host=redis_host,
        redis_port=redis_port,
        redis_db=redis_db,
    )
    event_bus_middleware.start()
    inference_stream_middleware.start()

    module = module_factory(event_bus_middleware, config_dict, paths, inference_stream_middleware)
    module.start(video_path, run_id)

    inference_stream_middleware.stop()
    event_bus_middleware.stop()
    proc_logger.info(f"{module_name} 进程完成本轮推理 run_id={run_id}，顺利退出并 100% 释放 GPU VRAM")


def run_voice_process(
    config_dict: dict[str, Any],
    paths_dict: dict[str, str],
    video_path: str,
    run_id: str,
) -> None:
    """运行语音处理子进程."""
    from perception.voice import VoiceModule

    _run_module_process("voice", VoiceModule, config_dict, paths_dict, video_path, run_id)


def run_tracker_process(
    config_dict: dict[str, Any],
    paths_dict: dict[str, str],
    video_path: str,
    run_id: str,
) -> None:
    """运行多目标跟踪子进程."""
    from perception.tracker import TrackerModule

    _run_module_process(
        "tracker",
        TrackerModule,
        config_dict,
        paths_dict,
        video_path,
        run_id,
        env_setup=clear_ld_library_path,
    )


def run_behavior_process(
    config_dict: dict[str, Any],
    paths_dict: dict[str, str],
    video_path: str,
    run_id: str,
) -> None:
    """运行行为检测子进程."""
    from perception.behavior import BehaviorModule

    _run_module_process("behavior", BehaviorModule, config_dict, paths_dict, video_path, run_id)


def run_identity_process(
    config_dict: dict[str, Any],
    paths_dict: dict[str, str],
    video_path: str,
    run_id: str,
) -> None:
    """运行人员身份与在岗监控子进程."""
    from perception.identity import IdentityModule

    _run_module_process(
        "identity",
        IdentityModule,
        config_dict,
        paths_dict,
        video_path,
        run_id,
        env_setup=clear_ld_library_path,
    )


class PipelineOrchestrator:
    """流水线应用编排器: 负责推理子进程管理、Redis 状态清理、直推/对齐分发与收尾."""

    def __init__(
        self,
        config_dict: dict[str, Any],
        paths_dict: dict[str, str],
        event_bus_middleware: Any,
        inference_sync_middleware: Any,
        registry: Any,
        flow_recorder: Any,
        flow_evaluator: Any | None,
        app: Any,
        initial_result_dir: str,
        redis_factory: Callable[[], Any] | None = None,
        process_factory: Callable[..., Any] | None = None,
    ) -> None:
        """初始化应用编排器.

        Args:
            config_dict: 全局运行配置字典.
            paths_dict: 可序列化路径配置字典.
            event_bus_middleware: 事件总线中间件.
            inference_sync_middleware: 推理同步对齐中间件.
            registry: 规程注册表.
            flow_recorder: 流程事件记录器.
            flow_evaluator: 流程评估编排器, 关闭评估时为 None.
            app: FastAPI 应用实例.
            initial_result_dir: 初始结果输出目录.
            redis_factory: Redis 客户端工厂（供测试注入内存替身）.
            process_factory: 进程构造工厂（供测试注入进程替身）.
        """
        self._config_dict = config_dict
        self._paths_dict = paths_dict
        self._paths = _build_paths_config(paths_dict)
        self._event_bus_middleware = event_bus_middleware
        self._inference_sync_middleware = inference_sync_middleware
        self._registry = registry
        self._flow_recorder = flow_recorder
        self._flow_evaluator = flow_evaluator
        self._app = app
        self._flow_result_dir = initial_result_dir
        self._redis_factory = redis_factory or self._default_redis_factory
        self._process_factory = process_factory or multiprocessing.Process
        self._active_processes: list[tuple[str, Any]] = []

    def set_flow_evaluator(self, flow_evaluator: Any) -> None:
        """注入或更新流程评估编排器实例.

        Args:
            flow_evaluator: FlowEvaluationManager 实例或 None.
        """
        self._flow_evaluator = flow_evaluator

    def _default_redis_factory(self) -> redis.Redis:
        """构建默认 Redis 客户端连接."""
        return redis.Redis(
            host=str(self._config_dict.get("redis_host", DEFAULT_REDIS_HOST)),
            port=int(self._config_dict.get("redis_port", DEFAULT_REDIS_PORT)),
            db=int(self._config_dict.get("redis_db", DEFAULT_REDIS_DB)),
            decode_responses=True,
        )

    def stop_pipeline_processes(self, *, cancel_evaluation: bool = True) -> int:
        """停止本轮所有推理子进程并回收其状态码（SIGTERM 超时后强制 SIGKILL）.

        Args:
            cancel_evaluation: 是否同时重置评估编排器以取消在途评估任务, done 收尾时传 False.

        Returns:
            实际终止的子进程数量.
        """
        if cancel_evaluation and self._flow_evaluator is not None:
            self._flow_evaluator.reset()

        stopped_count = 0
        for proc_name, proc in list(self._active_processes):
            if proc.is_alive():
                logger.info(f"终止子进程 [{proc_name}]...")
                proc.terminate()
                proc.join(timeout=1.0)
                if proc.is_alive():
                    kill_fn = getattr(proc, "kill", None)
                    if callable(kill_fn):
                        logger.warning(f"子进程 [{proc_name}] 未响应 SIGTERM，强制 SIGKILL")
                        kill_fn()
                        proc.join(timeout=1.0)
                stopped_count += 1
            else:
                proc.join(timeout=0.1)
        self._active_processes.clear()
        multiprocessing.active_children()
        return stopped_count

    def clear_redis_state(self) -> None:
        """按前缀清空推理、模块与流水线相关的 Redis 状态."""
        try:
            client = self._redis_factory()
            for pattern in ("inference:*", "module:*", "pipeline:*"):
                for scan_key in client.scan_iter(pattern):
                    client.delete(scan_key)
            client.close()
            logger.info("已清空 Redis 推理数据")
        except Exception as cleanup_error:
            logger.error(f"清空 Redis 推理数据失败: {cleanup_error}")

    def on_pipeline_start(self, event: dict[str, Any]) -> None:
        """处理 pipeline.start 事件, 按配置拉起本轮推理子进程.

        Args:
            event: 总线消息字典, 其 "data" 字段须含 "run_id".
        """
        active_run_id = event.get("data", {}).get("run_id")
        if not active_run_id:
            return

        active_result_dir = str(self._paths.get_result_dir(active_run_id))
        self._flow_result_dir = active_result_dir
        self._config_dict["run_id"] = active_run_id

        self.stop_pipeline_processes()
        redirect_file_logger(os.path.join(active_result_dir, "run.log"))

        try:
            redis_client = self._redis_factory()
            redis_client.flushdb()
            redis_client.close()
            logger.info("已执行 r.flushdb() 彻底清空 Redis，准备新一轮全新推理")
        except Exception as flush_error:
            logger.error(f"清理 Redis 失败: {flush_error}")

        self._inference_sync_middleware.reset()
        if self._app.state.ws_handler:
            self._app.state.ws_handler.clear_vis_cache()
        if getattr(self._app.state, "vis_forwarder", None):
            self._app.state.vis_forwarder.stop()
            self._app.state.vis_forwarder.start()

        self._flow_recorder.reset()
        self._flow_recorder.set_result_dir(active_result_dir)
        rules_config = self._config_dict.get("rules", {})
        for rule_name, rule in self._registry.rules.items():
            if rules_config.get(rule_name, False):
                rule.reset()
                set_dir_fn = getattr(rule, "set_result_dir", None)
                if callable(set_dir_fn):
                    set_dir_fn(active_result_dir)

        if self._flow_evaluator:
            self._flow_evaluator.reset()
            self._flow_evaluator.set_result_dir(active_result_dir)

        front_video = str(self._config_dict.get("videos", {}).get("front") or "")
        pop_video = str(self._config_dict.get("videos", {}).get("pop") or "")

        modules_config = self._config_dict.get("modules", {})
        spawn_specs: list[tuple[str, Callable[..., None], str]] = []
        if modules_config.get("voice"):
            spawn_specs.append(("voice", run_voice_process, front_video))
        if modules_config.get("tracker"):
            spawn_specs.append(("tracker", run_tracker_process, front_video))
        if modules_config.get("behavior"):
            spawn_specs.append(("behavior", run_behavior_process, pop_video))
        identity_config = self._config_dict.get("identity", {}) or {}
        if modules_config.get("identity") and not identity_config.get("embedded", False):
            spawn_specs.append(("identity", run_identity_process, front_video))

        for proc_name, target_fn, video_arg in spawn_specs:
            proc = self._process_factory(
                target=target_fn,
                args=(self._config_dict, self._paths_dict, video_arg, active_run_id),
                name=proc_name,
                daemon=False,
            )
            proc.start()
            self._active_processes.append((proc_name, proc))

        logger.info(
            f"已按需启动 {len(self._active_processes)} 个推理子进程: "
            f"{[proc_name for proc_name, _ in self._active_processes]}"
        )

    def push_direct(self, event_type: str, event_payload: dict[str, Any]) -> None:
        """后端评估直推函数: 绕过对齐中间件直推 WebSocket 文本通道.

        Args:
            event_type: 事件类型, 同时作为事件的 source.
            event_payload: 事件载荷, 取其中 localSec / tag / data 三键.
        """
        if self._app.state.ws_handler:
            self._app.state.ws_handler.push_text(
                {
                    "source": event_type,
                    "localSec": event_payload.get("localSec"),
                    "tag": event_payload.get("tag"),
                    "data": event_payload.get("data"),
                }
            )
        else:
            self._inference_sync_middleware.push_display(event_type, event_payload)

    def push_sync(self, event_type: str, event_payload: dict[str, Any]) -> None:
        """系统通知推送: 经过对齐中间件与视频帧同步出屏.

        Args:
            event_type: 事件类型.
            event_payload: 事件载荷.
        """
        self._inference_sync_middleware.push_display(event_type, event_payload)

    def handle_inference_event(self, event: dict[str, Any] | None) -> None:
        """推理流推送回调, 处理正常 batch 与结束收尾信号.

        Args:
            event: 对齐后的 batch 字典, 或 None / done 哨兵表示流水线结束.
        """
        if event is None or (isinstance(event, dict) and event.get("source") == "done"):
            self._app.state.pipeline_state["status"] = "idle"
            logger.info("检测到流水线运行结束信号，已将 Web 状态置为 idle")
            if self._flow_result_dir:
                self._registry.save_all_results(self._flow_result_dir)
            try:
                if self._flow_evaluator is not None:
                    self._flow_evaluator.finalize()
            except Exception as eval_err:
                logger.error(f"FlowEvaluationManager finalize 失败: {eval_err}", exc_info=True)
            try:
                self._inference_sync_middleware.flush_remaining()
            except Exception as flush_err:
                logger.error(f"刷新剩余事件失败: {flush_err}", exc_info=True)
            self.stop_pipeline_processes(cancel_evaluation=False)
            self.clear_redis_state()
            logger.info("推理流与评估流程已全部完成，GPU 推理子进程与僵尸表项已 100% 清理，Web 保持运行")
            if getattr(self._app.state, "vis_forwarder", None):
                self._app.state.vis_forwarder.stop()
        self._app.state.ws_handler.push(event)


def run_web_process(
    config_dict: dict[str, Any],
    paths_dict: dict[str, str],
    run_id: str | None = None,
) -> None:
    """运行 Web 常驻控制进程, 装配中间件、规程引擎与评估编排器.

    Args:
        config_dict: 完整配置字典, 运行中会被写入 run_id / duration 等键.
        paths_dict: 可序列化的路径配置字典.
        run_id: 初始运行标识; None 时规则与评估器使用 result_root 级目录.
    """
    from interfaces.http_server import create_app
    from interfaces.vis_forwarder import VisStreamForwarder
    from rules.flow_recorder import FlowEventRecorder
    from rules.rule_base import RuleRegistry
    from runtime.event_bus import EventBusMiddleware
    from runtime.inference_sync import InferenceSyncMiddleware

    redis_host = str(config_dict.get("redis_host", DEFAULT_REDIS_HOST))
    redis_port = int(config_dict.get("redis_port", DEFAULT_REDIS_PORT))
    redis_db = int(config_dict.get("redis_db", DEFAULT_REDIS_DB))

    log_file = config_dict.get("_log_file")
    if log_file:
        add_root_file_handler(log_file)

    web_logger = setup_logger("process.web")
    web_logger.info("Web 进程启动")
    config_dict["run_id"] = run_id

    paths = _build_paths_config(paths_dict)
    event_bus_middleware = EventBusMiddleware(
        redis_host=redis_host,
        redis_port=redis_port,
        redis_db=redis_db,
        consumer_name="web_process",
    )

    video_duration_sec = probe_video_duration_sec(config_dict)
    config_dict["duration"] = video_duration_sec

    inference_sync_middleware = InferenceSyncMiddleware(
        fps=config_dict.get("fps", 30.0),
        expected_sources=expected_sources(config_dict),
        redis_host=redis_host,
        redis_port=redis_port,
        redis_db=redis_db,
        total_sec=video_duration_sec,
        event_bus_middleware=event_bus_middleware,
    )

    flow_result_dir = str(paths.get_result_dir(run_id)) if run_id else str(paths.result_root)

    registry = RuleRegistry()
    registry.discover(config_dict)

    flow_recorder = FlowEventRecorder(event_bus_middleware)
    flow_recorder.set_result_dir(flow_result_dir)
    web_logger.info(f"FlowEventRecorder 已创建, 结果目录: {flow_result_dir}")

    rules_config = config_dict.get("rules", {})
    for rule_name, rule in registry.rules.items():
        if rules_config.get(rule_name, False):
            set_dir_fn = getattr(rule, "set_result_dir", None)
            if callable(set_dir_fn):
                set_dir_fn(flow_result_dir)
            rule.subscribe_events(event_bus_middleware)
            web_logger.info(f"制度 {rule_name} 已订阅事件")
        else:
            web_logger.info(f"制度 {rule_name} 已禁用")

    app = create_app(
        config=config_dict,
        event_bus_middleware=event_bus_middleware,
        paths=paths,
        inference_sync_middleware=inference_sync_middleware,
    )
    vis_forwarder = VisStreamForwarder(
        app.state.ws_handler,
        redis_host=redis_host,
        redis_port=redis_port,
        redis_db=redis_db,
    )
    app.state.vis_forwarder = vis_forwarder

    os.environ["_EVAL_GPU"] = str(config_dict.get("gpu_map", {}).get("evaluation", config_dict.get("gpu_default", "1")))
    orchestrator = PipelineOrchestrator(
        config_dict=config_dict,
        paths_dict=paths_dict,
        event_bus_middleware=event_bus_middleware,
        inference_sync_middleware=inference_sync_middleware,
        registry=registry,
        flow_recorder=flow_recorder,
        flow_evaluator=None,
        app=app,
        initial_result_dir=flow_result_dir,
    )

    if config_dict.get("modules", {}).get("evaluation", True):
        from evaluation.flow_evaluation_manager import FlowEvaluationManager

        flow_evaluator = FlowEvaluationManager(
            event_bus_middleware=event_bus_middleware,
            result_dir=flow_result_dir,
            fps=config_dict.get("fps", 30.0),
            model_path=config_dict.get("evaluation", {}).get("model_path"),
            sync_fn=orchestrator.push_sync,
            direct_fn=orchestrator.push_direct,
            get_playback_sec_fn=lambda: app.state.ws_handler.get_playback_sec() if app.state.ws_handler else 0.0,
            redis_host=redis_host,
            redis_port=redis_port,
            redis_db=redis_db,
        )
        orchestrator.set_flow_evaluator(flow_evaluator)
        web_logger.info(f"FlowEvaluationManager 已创建, 结果目录: {flow_result_dir}")
    else:
        web_logger.info("大模型评估已禁用(modules.evaluation=false), 跳过 FlowEvaluationManager 创建")

    app.state.stop_pipeline = orchestrator.stop_pipeline_processes
    event_bus_middleware.subscribe("pipeline.start", orchestrator.on_pipeline_start)
    event_bus_middleware.start()

    inference_sync_middleware.set_push_callback(orchestrator.handle_inference_event)
    inference_sync_middleware.start()

    web_logger.info("启动 FastAPI 服务器")
    uvicorn_mod = importlib.import_module("uvicorn")
    web_port = int(config_dict.get("app", {}).get("port", 5002))
    try:
        uvicorn_mod.run(app, host="0.0.0.0", port=web_port, log_level="warning")
    finally:
        stopped = orchestrator.stop_pipeline_processes()
        orchestrator.clear_redis_state()
        if getattr(app.state, "vis_forwarder", None):
            app.state.vis_forwarder.stop()
        inference_sync_middleware.stop()
        event_bus_middleware.stop()
        web_logger.info(f"Web 进程退出，已终止 {stopped} 个推理子进程并清理 Redis")


def build_arg_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器.

    Returns:
        配置好启动参数的 ArgumentParser 实例.
    """
    parser = argparse.ArgumentParser(description="核电站监护制合规检测系统")
    parser.add_argument("--gpu", type=str, default="0", help="GPU 编号 (默认: 0)")
    parser.add_argument("--config", type=str, default=None, help="配置文件路径")
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="HTTP 端口 (默认: config.yaml 的 app.port)",
    )
    parser.add_argument(
        "--redis-db",
        type=int,
        default=None,
        help="Redis 库号 (默认: config.yaml 的 redis.db)",
    )
    return parser


def run_cli(argv: Sequence[str] | None = None, base_dir: str | None = None) -> None:
    """CLI 主入口：加载配置、初始化运行目录与 Redis 并启动 Web 服务进程.

    Args:
        argv: 可选命令行参数序列.
        base_dir: 可选项目根目录.
    """
    parsed = build_arg_parser().parse_args(argv)
    root_dir = base_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    config_path = parsed.config or os.path.join(root_dir, "config.yaml")
    config = ConfigManager(config_path)
    paths = PathConfig.from_config(config.to_dict(), root_dir)

    logger.info(f"FPS={config.fps}, GPU={config.gpu_default}")
    logger.info(f"数据目录: {paths.data_root}")
    logger.info(f"模型目录: {paths.model_root}")
    logger.info(f"结果目录: {paths.result_root}")

    fps = probe_video_fps(config.video_path, config.fps)

    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    result_dir = str(paths.get_result_dir(run_id))
    for sub in _RESULT_SUBDIRS:
        os.makedirs(os.path.join(result_dir, sub), exist_ok=True)
    logger.info(f"结果目录: {result_dir}")

    log_file = os.path.join(result_dir, "run.log")
    add_root_file_handler(log_file)
    logger.info(f"日志文件: {log_file}")

    config_dict = config.to_dict()
    config_dict["fps"] = fps
    config_dict["gpu_map"] = config.gpu_map
    config_dict["gpu_default"] = parsed.gpu or config.gpu_default
    redis_config = config_dict.get("redis", {})
    redis_host = str(redis_config.get("host", DEFAULT_REDIS_HOST))
    redis_port = int(redis_config.get("port", DEFAULT_REDIS_PORT))
    redis_db = int(parsed.redis_db if parsed.redis_db is not None else redis_config.get("db", DEFAULT_REDIS_DB))
    config_dict["redis_host"] = redis_host
    config_dict["redis_port"] = redis_port
    config_dict["redis_db"] = redis_db
    if parsed.port is not None:
        config_dict.setdefault("app", {})["port"] = parsed.port
    logger.info(
        f"Web 端口: {config_dict.get('app', {}).get('port', 5002)}, Redis: {redis_host}:{redis_port}/{redis_db}"
    )
    config_dict["_log_file"] = log_file
    paths_dict = {
        "data_root": str(paths.data_root),
        "model_root": str(paths.model_root),
        "result_root": str(paths.result_root),
        "base_dir": str(paths.base_dir),
    }

    redis_client = redis.Redis(host=redis_host, port=redis_port, db=redis_db)
    redis_client.flushdb()
    redis_client.close()
    logger.info("已清理 Redis 缓存，准备启动 Web 服务进程")

    run_web_process(config_dict, paths_dict, run_id)
