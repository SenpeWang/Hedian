"""感知模块基类.

统一 Voice / Tracker / Gaze / Behavior / Identity 等感知模块的初始化、处理、保存接口,
以及向推理流与消息总线中间件的推送方式.
"""

import logging
import time
from abc import ABC, abstractmethod
from typing import Any

from infra.path_manager import PathConfig
from runtime.event_bus import EventBusMiddleware, EventTopic
from runtime.inference_stream import InferenceStreamMiddleware
from runtime.inference_sync import InferenceSyncMiddleware


class BaseModule(ABC):
    """感知模块基类.

    所有感知模块必须继承此类并实现:
    - module_name: 模块名称
    - initialize(): 初始化模块
    - process_video(): 处理视频
    - save_results(): 保存结果

    典型用法:
        module = MyModule(event_bus_middleware, config, paths, inference_stream_middleware)
        module.start(video_path, run_id)
    """

    def __init__(
        self,
        event_bus_middleware: EventBusMiddleware,
        config: dict,
        paths: PathConfig,
        inference_stream_middleware: InferenceStreamMiddleware | InferenceSyncMiddleware,
    ) -> None:
        """初始化感知模块.

        Args:
            event_bus_middleware: 跨进程消息总线中间件.
            config: 配置字典.
            paths: 路径配置.
            inference_stream_middleware: 推理流写入端中间件(InferenceStreamMiddleware, 模块进程)
                或同步对齐中间件(InferenceSyncMiddleware, Web 进程).
        """
        self.event_bus_middleware = event_bus_middleware
        self.config = config
        self.paths = paths
        self.inference_stream_middleware = inference_stream_middleware
        self.logger = logging.getLogger(f"module.{self.module_name}")
        self._running = False
        self._start_time = 0.0
        self._run_id: str | None = None
        self._inference_sources: set[str] = set()
        self._borrowed_sources: set[str] = set()
        self._independent_progress_sources: set[str] = set()
        self._last_progress_push = 0.0
        self._last_align_log_ts = 0.0

        self.event_bus_middleware.subscribe(EventTopic.SAVE_KEY_MOMENTS, self._on_save_key_moments)

    def _on_save_key_moments(self, event: dict) -> None:
        """响应评估器的 SAVE_KEY_MOMENTS 事件, 立即保存当前 key_moments.

        这样在 FLOW_ENDED 触发时, 各模块的数据已经落盘, 评估器可以马上读取.

        Args:
            event: 总线消息字典(本方法不使用其内容, 仅触发保存).
        """
        if self._run_id:
            try:
                self.save_results(self._run_id)
                self.logger.info(f"响应 SAVE_KEY_MOMENTS，已保存 {self.module_name} 结果")
            except Exception as err:
                self.logger.error(f"响应 SAVE_KEY_MOMENTS 保存失败: {err}", exc_info=True)

    @property
    @abstractmethod
    def module_name(self) -> str:
        """模块名称.

        Returns:
            模块名称, 如 'voice', 'tracker', 'gaze', 'behavior', 'identity'.
        """
        pass

    @abstractmethod
    def initialize(self) -> bool:
        """初始化模块(加载模型等).

        Returns:
            初始化是否成功.
        """
        pass

    @abstractmethod
    def process_video(self, video_path: str) -> None:
        """处理视频.

        Args:
            video_path: 视频文件路径.
        """
        pass

    @abstractmethod
    def save_results(self, run_id: str) -> None:
        """保存结果.

        Args:
            run_id: 运行 ID.
        """
        pass

    def start(self, video_path: str, run_id: str) -> None:
        """启动模块(模板方法).

        按顺序执行: 初始化 -> 处理视频 -> 保存结果.

        Args:
            video_path: 视频文件路径.
            run_id: 运行 ID.
        """
        self.logger.info(f"模块 {self.module_name} 启动")
        self._running = True
        self._start_time = time.time()
        self._run_id = run_id

        try:
            self.logger.info("初始化中...")
            if not self.initialize():
                self.logger.error("初始化失败")
                return

            self.logger.info(f"处理视频: {video_path}")
            self.process_video(video_path)

            self.logger.info("保存结果...")
            self.save_results(run_id)

            elapsed = time.time() - self._start_time
            self.logger.info(f"模块 {self.module_name} 完成，耗时 {elapsed:.1f}s")

        except Exception as err:
            self.logger.error(f"模块 {self.module_name} 错误: {err}", exc_info=True)
        finally:
            self._running = False
            try:
                if isinstance(self.inference_stream_middleware, InferenceStreamMiddleware):
                    owned = self._inference_sources - self._borrowed_sources
                    self.inference_stream_middleware.mark_owned_done(owned)
            except Exception as err:
                self.logger.warning(f"模块 {self.module_name} 上报 source 结束信号失败: {err}")

    def stop(self) -> None:
        """停止模块.

        仅清除运行标记, 不等待 process_video 中的工作完成.
        """
        self._running = False
        self.logger.info(f"模块 {self.module_name} 停止")

    def update_progress(self, current: float, total: float | None = None) -> None:
        """更新进度(per-source 写入).

        借用 source 与独立进度 source 跳过. 进度事件按 0.3 秒节流推送给前端.

        Args:
            current: 当前进度值(本地时间秒).
            total: 进度总量; None 或非正数时不向前端推送.
        """
        for source in self._inference_sources:
            if source in self._borrowed_sources or source in self._independent_progress_sources:
                continue
            if isinstance(self.inference_stream_middleware, InferenceStreamMiddleware):
                self.inference_stream_middleware.update_module_time(source, current)
        if total and total > 0:
            now = time.time()
            if now - self._last_progress_push >= 0.3:
                self._last_progress_push = now
                pct = min(100.0, current / total * 100.0)
                self.push_display(
                    "progress",
                    {
                        "localSec": round(current, 2),
                        "tag": "progress",
                        "data": {
                            "label": self.module_name,
                            "pct": round(pct, 1),
                        },
                    },
                )

    def push_display(self, event_type: str, payload_body: dict[str, Any]) -> None:
        """推送数据到推理流中间件.

        非即时类型(progress / video_start 以外)自动登记为本模块归属 source.

        Args:
            event_type: 事件类型, 同时作为推理流的 source.
            payload_body: 事件载荷.
        """
        if event_type not in ("progress", "video_start"):
            self._inference_sources.add(event_type)
        self.inference_stream_middleware.push_display(event_type, payload_body)

    def push_event(self, msg_type: str, payload_body: dict[str, Any], timestamp: float = 0.0) -> None:
        """推送事件到跨进程消息总线中间件.

        Args:
            msg_type: 消息类型.
            payload_body: 业务载荷.
            timestamp: 事件时间戳; 0.0 表示未提供.
        """
        self.event_bus_middleware.publish(msg_type, payload_body, timestamp=timestamp)
