"""核电站监护制合规检测系统入口文件.

架构:
  main.py        -> 协调器，启动各模块进程
  core/          -> 核心框架（消息总线、配置、聚合器、模块基类）
  modules/       -> 业务模块（语音、Tracker、注视、行为）
  rules/         -> 规则层（监护制、自唱票）
  evaluation/    -> 评估层（规则评估、大模型评估）
  web/           -> 前端层（HTTP 服务器、WebSocket）

多进程架构:
  每个模块运行在独立进程中，通过 Redis 通信。
"""

import sys
import os
import glob
import threading
import time

try:
    _nv_root = os.path.join(
        sys.prefix,
        "lib",
        "python%d.%d" % sys.version_info[:2],
        "site-packages",
        "nvidia",
    )
    if not os.path.isdir(_nv_root):
        import site

        for _site_pkg in site.getsitepackages():
            _candidate = os.path.join(_site_pkg, "nvidia")
            if os.path.isdir(_candidate):
                _nv_root = _candidate
                break
    _nv_libs = glob.glob(os.path.join(_nv_root, "*", "lib"))
    if _nv_libs:
        _current = os.environ.get("LD_LIBRARY_PATH", "")
        os.environ["LD_LIBRARY_PATH"] = ":".join(_nv_libs) + (
            ":" + _current if _current else ""
        )
except Exception:
    pass

import argparse
import multiprocessing
import redis
import cv2
from datetime import datetime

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
args = parser.parse_args()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)
os.chdir(BASE_DIR)

from core.config_manager import (
    ConfigManager,
)
from core.path_manager import PathConfig
from core.logger import setup_logger, add_root_file_handler

REDIS_HOST = "localhost"
REDIS_PORT = 6379
REDIS_DB = 0

logger = setup_logger("main")


def _expected_sources(config_dict: dict) -> set:
    """按本轮启用的模块推导参与对齐的 source 集合.

    gaze 内嵌于 tracker 进程（无独立子进程），故仅在 tracker 启用时才计入。

    Args:
        config_dict: 完整配置字典, 读取其中 "modules" 开关.

    Returns:
        参与 global_sec 对齐与流水线 done 判定的 source 名称集合.
    """
    modules_config = config_dict.get("modules", {})
    expected_sources = set()
    if modules_config.get("voice", False):
        expected_sources.add("voice")
    if modules_config.get("behavior", False):
        expected_sources.add("behavior")
    if modules_config.get("tracker", False):
        expected_sources.add("tracking")
        if modules_config.get("gaze", False):
            expected_sources.add("gaze")
    if modules_config.get("identity", False):
        expected_sources.add("identity")
    return expected_sources


def _run_module_process(
    module_name: str,
    module_factory,
    config_dict: dict,
    paths_dict: dict,
    video_path: str,
    run_id: str,
    *,
    env_setup=None,
) -> None:
    """业务模块进程的通用模板（单次推理，完成后自动退出释放 VRAM）.

    Args:
        module_name: 模块名, 用于取 gpu_map 与日志标识.
        module_factory: 模块构造函数(如 VoiceModule).
        config_dict: 完整配置字典.
        paths_dict: 可序列化的路径配置字典.
        video_path: 待推理视频路径.
        run_id: 本轮运行标识.
        env_setup: 可选的环境变量修正回调, 在导入模块前执行.
    """
    os.environ["CUDA_VISIBLE_DEVICES"] = str(
        config_dict.get("gpu_map", {}).get(
            module_name, config_dict.get("gpu_default", "0")
        )
    )
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError(
            f"[{module_name}] CUDA 初始化失败(CUDA_VISIBLE_DEVICES="
            f"{os.environ['CUDA_VISIBLE_DEVICES']}), "
            "按约定禁止 CPU 回退, 拒绝启动"
        )
    from pathlib import Path
    from core.event_bus import EventBus
    from core.inference_stream import InferenceStream
    from core.path_manager import PathConfig

    global REDIS_HOST, REDIS_PORT, REDIS_DB
    REDIS_HOST = config_dict.get("redis_host", REDIS_HOST)
    REDIS_PORT = int(config_dict.get("redis_port", REDIS_PORT))
    REDIS_DB = int(config_dict.get("redis_db", REDIS_DB))

    if env_setup:
        env_setup()

    _log_file = config_dict.get("_log_file")
    if _log_file:
        add_root_file_handler(_log_file)

    logger = setup_logger(f"process.{module_name}")
    logger.info(f"{module_name} 进程启动，run_id={run_id}")

    _parent_pid = os.getppid()

    def _exit_on_parent_death() -> None:
        """父进程消失后立即终止本进程."""
        while True:
            time.sleep(5.0)
            if os.getppid() != _parent_pid:
                logger.warning(f"{module_name} 检测到父进程已退出，立即终止自身")
                os._exit(0)

    threading.Thread(target=_exit_on_parent_death, daemon=True).start()

    paths = PathConfig(
        base_dir=Path(paths_dict["base_dir"]),
        data_root=Path(paths_dict["data_root"]),
        model_root=Path(paths_dict["model_root"]),
        result_root=Path(paths_dict["result_root"]),
    )

    active_result_dir = str(paths.get_result_dir(run_id))
    for sub in ("voice", "tracker", "gaze", "behavior", "identity", "qwen", "evaluation"):
        os.makedirs(os.path.join(active_result_dir, sub), exist_ok=True)

    new_log_file = os.path.join(active_result_dir, "run.log")
    from core.logger import redirect_file_logger

    redirect_file_logger(new_log_file)

    event_bus = EventBus(
        redis_host=REDIS_HOST,
        redis_port=REDIS_PORT,
        redis_db=REDIS_DB,
        consumer_name=f"{module_name}_process",
    )
    inference_stream = InferenceStream(
        fps=config_dict.get("fps", 30),
        redis_host=REDIS_HOST,
        redis_port=REDIS_PORT,
        redis_db=REDIS_DB,
    )
    event_bus.start()
    inference_stream.start()

    module = module_factory(event_bus, config_dict, paths, inference_stream)
    module.start(video_path, run_id)

    inference_stream.stop()
    event_bus.stop()
    logger.info(
        f"{module_name} 进程完成本轮推理 run_id={run_id}，顺利退出并 100% 释放 GPU VRAM"
    )


def run_voice_process(config_dict, paths_dict, video_path, run_id) -> None:
    """运行语音处理进程.

    Args:
        config_dict: 完整配置字典.
        paths_dict: 可序列化的路径配置字典.
        video_path: 待推理视频路径.
        run_id: 本轮运行标识.
    """
    from modules.voice import VoiceModule

    _run_module_process(
        "voice", VoiceModule, config_dict, paths_dict, video_path, run_id
    )


def run_tracker_process(
    config_dict, paths_dict, video_path, run_id
) -> None:
    """运行跟踪器处理进程.

    Args:
        config_dict: 完整配置字典.
        paths_dict: 可序列化的路径配置字典.
        video_path: 待推理视频路径.
        run_id: 本轮运行标识.
    """

    def _env_setup() -> None:
        """清理 LD_LIBRARY_PATH, 避免 nvidia pip 运行时库被 PyTorch 误链接."""
        if "LD_LIBRARY_PATH" in os.environ:
            del os.environ["LD_LIBRARY_PATH"]

    from modules.tracker import TrackerModule

    _run_module_process(
        "tracker",
        TrackerModule,
        config_dict,
        paths_dict,
        video_path,
        run_id,
        env_setup=_env_setup,
    )


def run_behavior_process(config_dict, paths_dict, video_path, run_id) -> None:
    """运行行为处理进程.

    Args:
        config_dict: 完整配置字典.
        paths_dict: 可序列化的路径配置字典.
        video_path: 待推理视频路径.
        run_id: 本轮运行标识.
    """
    from modules.behavior import BehaviorModule

    _run_module_process(
        "behavior", BehaviorModule, config_dict, paths_dict, video_path, run_id
    )


def run_identity_process(config_dict, paths_dict, video_path, run_id) -> None:
    """运行人员身份与在岗监控进程.

    Args:
        config_dict: 完整配置字典.
        paths_dict: 可序列化的路径配置字典.
        video_path: 待推理视频路径（前置视角）.
        run_id: 本轮运行标识.
    """

    def _env_setup() -> None:
        """清理 LD_LIBRARY_PATH."""
        if "LD_LIBRARY_PATH" in os.environ:
            del os.environ["LD_LIBRARY_PATH"]

    from modules.identity import IdentityModule

    _run_module_process(
        "identity",
        IdentityModule,
        config_dict,
        paths_dict,
        video_path,
        run_id,
        env_setup=_env_setup,
    )


def run_web_process(config_dict, paths_dict, run_id=None) -> None:
    """运行 web 进程.

    启动事件总线、推理同步器、规则与评估器, 并按需拉起推理子进程,
    最后阻塞在 uvicorn 上.

    Args:
        config_dict: 完整配置字典, 运行中会被写入 run_id / duration 等键.
        paths_dict: 可序列化的路径配置字典.
        run_id: 初始运行标识; None 时规则与评估器使用 result_root 级目录.
    """
    from pathlib import Path
    from core.event_bus import EventBus
    from core.inference_sync import InferenceSync
    from core.path_manager import PathConfig
    from web.http_server import create_app

    global REDIS_HOST, REDIS_PORT, REDIS_DB
    REDIS_HOST = config_dict.get("redis_host", REDIS_HOST)
    REDIS_PORT = int(config_dict.get("redis_port", REDIS_PORT))
    REDIS_DB = int(config_dict.get("redis_db", REDIS_DB))

    _log_file = config_dict.get("_log_file")
    if _log_file:
        add_root_file_handler(_log_file)

    logger = setup_logger("process.web")
    logger.info("Web 进程启动")
    config_dict["run_id"] = run_id

    paths = PathConfig(
        base_dir=Path(paths_dict["base_dir"]),
        data_root=Path(paths_dict["data_root"]),
        model_root=Path(paths_dict["model_root"]),
        result_root=Path(paths_dict["result_root"]),
    )
    event_bus = EventBus(
        redis_host=REDIS_HOST,
        redis_port=REDIS_PORT,
        redis_db=REDIS_DB,
        consumer_name="web_process",
    )
    video_duration = 0.0
    try:
        video_paths = []
        for view_key in ("front", "pop"):
            video_path = config_dict.get("videos", {}).get(view_key)
            if video_path:
                video_paths.append(video_path)
        if not video_paths and config_dict.get("video_path"):
            video_paths.append(config_dict["video_path"])
        for video_path in video_paths:
            cap = cv2.VideoCapture(video_path)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            video_fps = cap.get(cv2.CAP_PROP_FPS) or config_dict.get("fps", 30)
            if total_frames > 0 and video_fps > 0:
                total_sec = total_frames / video_fps
                video_duration = max(video_duration, total_sec)
                logger.info(
                    f"视频 {video_path}: {total_frames}帧@{video_fps:.1f}fps, "
                    f"时长 {total_sec:.2f}s"
                )
            cap.release()
        logger.info(f"读取视频时长完成（取最大）: {video_duration:.2f}s")
    except Exception as e:
        logger.error(f"读取视频时长失败: {e}", exc_info=True)

    config_dict["duration"] = video_duration

    inference_sync = InferenceSync(
        fps=config_dict.get("fps", 30),
        expected_sources=_expected_sources(config_dict),
        redis_host=REDIS_HOST,
        redis_port=REDIS_PORT,
        redis_db=REDIS_DB,
        total_sec=video_duration,
        event_bus=event_bus,
    )
    flow_result_dir = (
        str(paths.get_result_dir(run_id)) if run_id else str(paths.result_root)
    )
    flow_evaluator = None

    from rules.rule_base import RuleRegistry
    from rules.flow_recorder import FlowEventRecorder

    registry = RuleRegistry()
    registry.discover(config_dict)

    flow_recorder = FlowEventRecorder(event_bus)
    flow_recorder.set_result_dir(flow_result_dir)
    logger.info(f"FlowEventRecorder 已创建, 结果目录: {flow_result_dir}")

    rules_config = config_dict.get("rules", {})
    for rule_name, rule in registry._rules.items():
        if rules_config.get(rule_name, False):
            if hasattr(rule, "set_result_dir"):
                rule.set_result_dir(flow_result_dir)
            rule.subscribe_events(event_bus)
            logger.info(f"制度 {rule_name} 已订阅事件")
        else:
            logger.info(f"制度 {rule_name} 已禁用")

    active_worker_processes = []

    def stop_pipeline_processes() -> int:
        """停止本轮所有推理子进程并回收其状态码.

        Returns:
            实际终止的子进程数量.
        """
        count = 0
        for proc_name, proc in list(active_worker_processes):
            if proc.is_alive():
                logger.info(f"终止子进程 [{proc_name}]...")
                proc.terminate()
                proc.join(timeout=1.0)
                count += 1
            else:
                proc.join(timeout=0.1)
        active_worker_processes.clear()
        multiprocessing.active_children()
        return count

    def clear_redis_state() -> None:
        """清空推理、模块与流水线相关的 Redis 状态.

        正常收尾与 Web 进程退出共用同一套清理逻辑, 避免残留的推理流长期占用内存.
        """
        try:
            client = redis.Redis(
                host=REDIS_HOST,
                port=REDIS_PORT,
                db=REDIS_DB,
                decode_responses=True,
            )
            for pattern in ("inference:*", "module:*", "pipeline:*"):
                for scan_key in client.scan_iter(pattern):
                    client.delete(scan_key)
            client.close()
            logger.info("已清空 Redis 推理数据")
        except Exception as cleanup_error:
            logger.error(f"清空 Redis 推理数据失败: {cleanup_error}")

    def on_pipeline_start(event: dict) -> None:
        """处理 pipeline.start 事件, 按配置拉起本轮推理子进程.

        Args:
            event: 总线消息字典, 其 "data" 字段须含 "run_id".
        """
        nonlocal flow_result_dir
        payload = event.get("data", {})
        active_run_id = payload.get("run_id")
        if not active_run_id:
            return
        active_result_dir = str(paths.get_result_dir(active_run_id))
        flow_result_dir = active_result_dir
        config_dict["run_id"] = active_run_id

        stop_pipeline_processes()

        new_log_file = os.path.join(active_result_dir, "run.log")
        from core.logger import redirect_file_logger

        redirect_file_logger(new_log_file)

        try:
            redis_client = redis.Redis(
                host=REDIS_HOST,
                port=REDIS_PORT,
                db=REDIS_DB,
                decode_responses=True,
            )
            redis_client.flushdb()
            redis_client.close()
            logger.info(
                "已执行 r.flushdb() 彻底清空 Redis，准备新一轮全新推理"
            )
        except Exception as e:
            logger.error(f"清理 Redis 失败: {e}")

        inference_sync.reset()
        if app.state.ws_handler:
            app.state.ws_handler.clear_vis_cache()
        if getattr(app.state, "vis_forwarder", None):
            app.state.vis_forwarder.stop()
            app.state.vis_forwarder.start()
        flow_recorder.reset()
        flow_recorder.set_result_dir(active_result_dir)
        for rule_name, rule in registry._rules.items():
            if rules_config.get(rule_name, False):
                rule.reset()
                if hasattr(rule, "set_result_dir"):
                    rule.set_result_dir(active_result_dir)

        if flow_evaluator:
            flow_evaluator.reset()
            flow_evaluator.set_result_dir(active_result_dir)

        front_video = config_dict.get("videos", {}).get(
            "front"
        ) or config_dict.get("video_path")
        pop_video = config_dict.get("videos", {}).get(
            "pop"
        ) or config_dict.get("video_path")

        if config_dict.get("modules", {}).get("voice"):
            proc = multiprocessing.Process(
                target=run_voice_process,
                args=(config_dict, paths_dict, front_video, active_run_id),
                name="voice",
                daemon=False,
            )
            proc.start()
            active_worker_processes.append(("voice", proc))

        if config_dict.get("modules", {}).get("tracker"):
            proc = multiprocessing.Process(
                target=run_tracker_process,
                args=(config_dict, paths_dict, front_video, active_run_id),
                name="tracker",
                daemon=False,
            )
            proc.start()
            active_worker_processes.append(("tracker", proc))

        if config_dict.get("modules", {}).get("behavior"):
            proc = multiprocessing.Process(
                target=run_behavior_process,
                args=(config_dict, paths_dict, pop_video, active_run_id),
                name="behavior",
                daemon=False,
            )
            proc.start()
            active_worker_processes.append(("behavior", proc))

        identity_cfg = config_dict.get("identity", {}) or {}
        if (
            config_dict.get("modules", {}).get("identity")
            and not identity_cfg.get("embedded", False)
        ):
            proc = multiprocessing.Process(
                target=run_identity_process,
                args=(config_dict, paths_dict, front_video, active_run_id),
                name="identity",
                daemon=False,
            )
            proc.start()
            active_worker_processes.append(("identity", proc))

        logger.info(
            f"已按需启动 {len(active_worker_processes)} 个推理子进程: "
            f"{[proc_name for proc_name, _ in active_worker_processes]}"
        )

    event_bus.subscribe("pipeline.start", on_pipeline_start)
    event_bus.start()

    app = create_app(
        config=config_dict,
        event_bus=event_bus,
        paths=paths,
        inference_sync=inference_sync,
    )
    app.state.stop_pipeline = stop_pipeline_processes

    from web.vis_forwarder import VisStreamForwarder

    vis_forwarder = VisStreamForwarder(
        app.state.ws_handler,
        redis_host=REDIS_HOST,
        redis_port=REDIS_PORT,
        redis_db=REDIS_DB,
    )
    app.state.vis_forwarder = vis_forwarder

    def push_direct(event_type: str, data: dict) -> None:
        """后端评估直推函数.

        完全绕过对齐中间件, 零阻塞、零延迟直推 WebSocket 文本管道;
        无 WebSocket 连接时退回对齐中间件.

        Args:
            event_type: 事件类型, 同时作为事件的 source.
            data: 事件载荷, 取其中 localSec / tag / data 三键.
        """
        if app.state.ws_handler:
            app.state.ws_handler.push_text(
                {
                    "source": event_type,
                    "localSec": data.get("localSec"),
                    "tag": data.get("tag"),
                    "data": data.get("data"),
                }
            )
        else:
            inference_sync.push_display(event_type, data)

    def push_sync(event_type: str, data: dict) -> None:
        """系统通知推送.

        经过对齐中间件打包入 Batch meta, 与视频帧物理时间点同帧出屏.

        Args:
            event_type: 事件类型.
            data: 事件载荷.
        """
        inference_sync.push_display(event_type, data)

    os.environ["_EVAL_GPU"] = str(
        config_dict.get("gpu_map", {}).get(
            "evaluation", config_dict.get("gpu_default", "1")
        )
    )
    if config_dict.get("modules", {}).get("evaluation", True):
        from evaluation.flow_evaluation_manager import FlowEvaluationManager

        flow_evaluator = FlowEvaluationManager(
            event_bus=event_bus,
            result_dir=flow_result_dir,
            fps=config_dict.get("fps", 30),
            model_path=config_dict.get("evaluation", {}).get("model_path"),
            sync_fn=push_sync,
            direct_fn=push_direct,
            get_playback_sec_fn=lambda: (
                app.state.ws_handler.get_playback_sec()
                if app.state.ws_handler
                else 0.0
            ),
        )
        logger.info(
            f"FlowEvaluationManager 已创建, 结果目录: {flow_result_dir}"
        )
    else:
        flow_evaluator = None
        logger.info(
            "大模型评估已禁用(modules.evaluation=false), "
            "跳过 FlowEvaluationManager 创建"
        )

    def push_inference_event(event) -> None:
        """推理流推送回调.

        正常时把 batch 推给前端; 收到 None 或 source=="done" 信号时收尾本轮推理
        (保存制度结果、finalize 评估器、刷新剩余事件、回收子进程、清理 Redis).

        Args:
            event: 对齐后的 batch 字典, 或 None / done 哨兵表示流水线结束.
        """
        if event is None or (
            isinstance(event, dict) and event.get("source") == "done"
        ):
            app.state.pipeline_state["status"] = "idle"
            logger.info("检测到流水线运行结束信号，已将 Web 状态置为 idle")
            if flow_result_dir:
                registry.save_all_results(flow_result_dir)
            try:
                if flow_evaluator is not None:
                    flow_evaluator.finalize()
            except Exception as e:
                logger.error(
                    f"FlowEvaluationManager finalize 失败: {e}", exc_info=True
                )
            try:
                inference_sync.flush_remaining()
            except Exception as e:
                logger.error(f"刷新剩余事件失败: {e}", exc_info=True)
            stop_pipeline_processes()
            clear_redis_state()
            logger.info(
                "推理流与评估流程已全部完成，GPU 推理子进程与僵尸表项已 100% 清理，Web 保持运行"
            )
            if getattr(app.state, "vis_forwarder", None):
                app.state.vis_forwarder.stop()
        app.state.ws_handler.push(event)

    inference_sync.set_push_callback(push_inference_event)
    inference_sync.start()

    logger.info("启动 FastAPI 服务器")
    import uvicorn

    web_port = int(config_dict.get("app", {}).get("port", 5002))
    try:
        uvicorn.run(app, host="0.0.0.0", port=web_port, log_level="warning")
    finally:
        stopped = stop_pipeline_processes()
        clear_redis_state()
        if getattr(app.state, "vis_forwarder", None):
            app.state.vis_forwarder.stop()
        inference_sync.stop()
        event_bus.stop()
        logger.info(
            f"Web 进程退出，已终止 {stopped} 个推理子进程并清理 Redis"
        )


def main() -> None:
    """入口主控制进程：只启动 Web 服务进程（0 MB 显存占用），等待用户在前端点击'开始测试'按需启动推理子进程."""
    global REDIS_HOST, REDIS_PORT, REDIS_DB
    config_path = args.config or os.path.join(BASE_DIR, "config.yaml")
    config = ConfigManager(config_path)
    paths = PathConfig.from_config(config.to_dict(), BASE_DIR)

    logger.info(f"FPS={config.fps}, GPU={config.gpu}")
    logger.info(f"数据目录: {paths.data_root}")
    logger.info(f"模型目录: {paths.model_root}")
    logger.info(f"结果目录: {paths.result_root}")

    cap = cv2.VideoCapture(config.video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or config.fps
    cap.release()

    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    result_dir = str(paths.get_result_dir(run_id))
    for sub in ("voice", "tracker", "gaze", "behavior", "qwen"):
        os.makedirs(os.path.join(result_dir, sub), exist_ok=True)
    logger.info(f"结果目录: {result_dir}")

    log_file = os.path.join(result_dir, "run.log")
    add_root_file_handler(log_file)
    logger.info(f"日志文件: {log_file}")

    config_dict = config.to_dict()
    config_dict["fps"] = fps
    config_dict["gpu"] = args.gpu
    config_dict["gpu_map"] = config.gpu_map
    config_dict["gpu_default"] = args.gpu or config.gpu_default
    _redis_config = config_dict.get("redis", {})
    config_dict["redis_host"] = _redis_config.get("host", REDIS_HOST)
    config_dict["redis_port"] = int(_redis_config.get("port", REDIS_PORT))
    config_dict["redis_db"] = int(_redis_config.get("db", REDIS_DB))
    REDIS_HOST = config_dict["redis_host"]
    REDIS_PORT = config_dict["redis_port"]
    REDIS_DB = config_dict["redis_db"]
    if args.port is not None:
        config_dict.setdefault("app", {})["port"] = args.port
    if args.redis_db is not None:
        config_dict["redis_db"] = args.redis_db
        REDIS_DB = args.redis_db
    logger.info(
        f"Web 端口: {config_dict.get('app', {}).get('port', 5002)}, "
        f"Redis: {REDIS_HOST}:{REDIS_PORT}/{REDIS_DB}"
    )
    config_dict["_log_file"] = log_file
    config_dict["video_path"] = config.video_path
    paths_dict = {
        "data_root": str(paths.data_root),
        "model_root": str(paths.model_root),
        "result_root": str(paths.result_root),
        "base_dir": str(paths.base_dir),
    }

    redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB)
    redis_client.flushdb()
    redis_client.close()
    logger.info("已清理 Redis 缓存，准备启动 Web 服务进程")

    run_web_process(config_dict, paths_dict, run_id)


if __name__ == "__main__":
    multiprocessing.set_start_method("spawn", force=True)
    main()
