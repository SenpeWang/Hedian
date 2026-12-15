"""流程数据提取模块.

负责从各模块的 JSON 文件中提取指定时间范围的事件数据。
从 Redis 读取模块实时进度，等待所有模块处理完再提取。
"""

import json
import logging
import os
import threading
import time
from typing import Any

import redis

from runtime.inference_stream import KEY_PROGRESS, KEY_SOURCE_DONE

logger = logging.getLogger("evaluation.data_extractor")


class FlowDataExtractor:
    """流程数据提取器.

    从各模块的 JSON 文件中提取指定时间范围的事件数据。
    从 Redis 读取模块实时进度，等待所有模块处理完再提取。
    """

    def __init__(self, result_dir: str, redis_client: Any | None = None) -> None:
        """初始化数据提取器.

        Args:
            result_dir: 结果目录路径.
            redis_client: Redis 客户端（用于读取模块进度），为 None 时自建.
        """
        self._result_dir = result_dir
        self._redis = redis_client or redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

        self._enabled_modules = {"voice", "tracker", "gaze", "behavior"}
        config_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.yaml")
        if os.path.exists(config_path):
            try:
                import yaml

                with open(config_path, encoding="utf-8") as file_obj:
                    config = yaml.safe_load(file_obj) or {}
                modules_cfg = config.get("modules", {})
                self._enabled_modules = set()
                if modules_cfg.get("voice", True):
                    self._enabled_modules.add("voice")
                if modules_cfg.get("tracker", True):
                    self._enabled_modules.add("tracker")
                    self._enabled_modules.add("gaze")
                if modules_cfg.get("behavior", True):
                    self._enabled_modules.add("behavior")
                logger.info(f"数据提取器初始化成功，当前启用的等待模块: {self._enabled_modules}")
            except Exception as error:
                logger.warning(f"数据提取器加载配置文件失败，默认等待全部模块: {error}")

    def extract(
        self,
        start_sec: float,
        end_sec: float,
        wait: bool = True,
        timeout: int = 300,
        cancel_event: threading.Event | None = None,
    ) -> tuple[
        list[dict[str, Any]],
        list[dict[str, Any]],
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        """提取指定时间范围的事件.

        Args:
            start_sec: 开始时间（秒）.
            end_sec: 结束时间（秒）.
            wait: 是否等待所有模块处理完.
            timeout: 超时时间（秒），默认 5 分钟.
            cancel_event: 可选取消信号，置位后提前中止等待并返回空四元组.

        Returns:
            四元组，依次为 voice/tracker/gaze/behavior 的事件列表.
        """
        if wait:
            logger.info(f"等待所有模块处理到 {end_sec}s...")
            self._wait_all_modules(end_sec, timeout, cancel_event=cancel_event)
            if cancel_event is not None and cancel_event.is_set():
                return ([], [], [], [])
            time.sleep(2.0)
            if cancel_event is not None and cancel_event.is_set():
                return ([], [], [], [])

        events = {
            source: self._extract_events_from_json(source, start_sec, end_sec)
            for source in ("voice", "tracker", "gaze", "behavior")
        }

        logger.info(
            f"提取事件完成: voice={len(events['voice'])}条, "
            f"tracker={len(events['tracker'])}条, gaze={len(events['gaze'])}条, "
            f"behavior={len(events['behavior'])}条, "
            f"时间范围={start_sec:.2f}s ~ {end_sec:.2f}s"
        )

        return (
            events["voice"],
            events["tracker"],
            events["gaze"],
            events["behavior"],
        )

    def save_extracted_data(self, flow_data: dict[str, Any]) -> None:
        """把提取拼接好的流程数据保存到 evaluation/extracted_*.json.

        Args:
            flow_data: 拼接完成的流程数据字典.
        """
        try:
            eval_dir = os.path.join(self._result_dir, "evaluation")
            os.makedirs(eval_dir, exist_ok=True)

            flow_id = flow_data.get("flow_id", "unknown_flow")
            flow_type = flow_data.get("flow_type", "unknown")
            filename = f"extracted_{flow_type}_{flow_id}.json"
            output_path = os.path.join(eval_dir, filename)

            with open(output_path, "w", encoding="utf-8") as file_obj:
                json.dump(flow_data, file_obj, ensure_ascii=False, indent=2)

            logger.info(f"提取拼接好的流程数据已成功保存到: {output_path}")

        except Exception as error:
            logger.error(f"保存提取的流程数据失败: {error}", exc_info=True)

    def _wait_all_modules(
        self,
        target_sec: float,
        timeout: int,
        cancel_event: threading.Event | None = None,
    ) -> None:
        """等待所有模块都处理到目标时间.

        从 Redis 读取 inference:progress（per-source 粒度，与 InferenceSyncMiddleware
        _compute_global_sec 一致），取所有未结束 source 的最小进度，当最小值
        >= target_sec 时返回；若 cancel_event 置位则立即中止等待。

        注意：进度字段名是 source 名（voice/tracking/gaze/video_front/
        video_pop 等），而非模块名。早期实现用 hget 按模块名
        读取 tracker/behavior，这两个字段永远不存在 → 恒为 0 → 每次都空等
        到 timeout，导致流程结束后评估被延迟数分钟。

        Args:
            target_sec: 目标时间（秒）.
            timeout: 超时时间（秒）.
            cancel_event: 可选取消信号.
        """
        wait_start = time.time()

        while True:
            if cancel_event is not None and cancel_event.is_set():
                logger.info("收到评估取消信号，停止等待模块进度")
                return

            progress = self._get_all_module_progress()

            if not progress:
                logger.warning("inference:progress 无可用 source 进度，跳过等待直接提取")
                return

            if min(progress.values()) >= target_sec:
                logger.info(f"所有模块都已处理到 {target_sec}s，进度: {progress}")
                return

            elapsed = time.time() - wait_start
            if elapsed > timeout:
                logger.warning(f"等待超时 ({timeout}s)，模块进度: {progress}")
                return

            logger.debug(f"等待中... 进度: {progress}, 目标: {target_sec}s")
            if cancel_event is not None:
                if cancel_event.wait(1.0):
                    logger.info("收到评估取消信号，停止等待模块进度")
                    return
            else:
                time.sleep(1)

    def _get_all_module_progress(self) -> dict[str, float]:
        """从 Redis 获取所有未结束 source 的实时进度.

        读取 inference:progress 全部字段（per-source），剔除已写入
        inference:source_done 的结束 source。

        Returns:
            {source_name: progress_sec}
        """
        try:
            all_progress = self._redis.hgetall(KEY_PROGRESS)
            done = self._redis.hgetall(KEY_SOURCE_DONE)
        except Exception as error:
            logger.error(f"读取模块进度失败: {error}")
            return {}

        progress: dict[str, float] = {}
        for source, val in all_progress.items():
            source_name = source.decode() if isinstance(source, bytes) else str(source)
            if source_name in done or source in done:
                continue
            try:
                progress[source_name] = float(val)
            except (TypeError, ValueError):
                continue
        return progress

    def _extract_events_from_json(self, source: str, start_sec: float, end_sec: float) -> list[dict[str, Any]]:
        """从 {source}/{source}_key_moments.json 提取时间范围内的事件.

        Args:
            source: 模块名（voice/tracker/gaze/behavior）.
            start_sec: 开始时间（秒）.
            end_sec: 结束时间（秒）.

        Returns:
            时间范围内的事件列表.
        """
        path = os.path.join(self._result_dir, source, f"{source}_key_moments.json")

        if not os.path.exists(path):
            logger.warning(f"{source}事件文件不存在: {path}")
            return []

        try:
            with open(path, encoding="utf-8") as file_obj:
                all_events = json.load(file_obj)

            return [event for event in all_events if start_sec <= (event.get("localSec") or 0) <= end_sec]

        except Exception as error:
            logger.error(f"加载{source}事件失败: {error}")
            return []
