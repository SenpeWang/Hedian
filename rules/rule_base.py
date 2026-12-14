"""制度抽象基类 + 注册表.

所有制度实现 BaseRule 接口。
RuleRegistry 自动发现 rules/ 子目录中的制度。
"""

import importlib
import inspect
import logging
import os
import pkgutil
from abc import ABC, abstractmethod
from typing import Any

from runtime.event_bus import EventBusMiddleware

logger = logging.getLogger("rules.base")


class BaseRule(ABC):
    """所有制度的抽象基类."""

    @abstractmethod
    def name(self) -> str:
        """制度名称，如 'supervision', 'self_ticket'.

        Returns:
            制度名称字符串.
        """
        pass

    @abstractmethod
    def subscribe_events(self, event_bus_middleware: EventBusMiddleware) -> None:
        """声明本制度关心哪些事件.

        Args:
            event_bus_middleware: 事件总线中间件.
        """
        pass

    def is_active(self) -> bool:
        """当前是否有活跃流程.

        Returns:
            当前是否存在活跃流程.
        """
        return getattr(self, "_active", False)

    def _close_flow(self, timestamp: float, source: str) -> dict[str, Any] | None:
        """关闭当前活跃流程（子类按需覆盖）.

        Args:
            timestamp: 流程结束时间戳（秒）.
            source: 结束来源标识.

        Returns:
            关闭的流程事件字典；未实现或无活跃流程时返回 None.
        """
        return None

    def finalize(self) -> dict[str, Any] | None:
        """视频结束时关闭流程.

        若存在活跃流程则分派给子类的 _close_flow 关闭；否则直接返回 None.

        Returns:
            关闭的流程事件字典；无活跃流程时返回 None.
        """
        if not self.is_active():
            return None
        return self._close_flow(timestamp=0, source="finalize")

    def _next_flow_id(self) -> int:
        """获取下一个流程 ID.

        Returns:
            自增后的流程 ID.
        """
        self._flow_counter = getattr(self, "_flow_counter", 0) + 1
        return self._flow_counter

    def reset(self) -> None:
        """新一轮推理前重置制度状态；子类可覆盖以清理更多内部状态."""
        self.finalize()
        self._flow_counter = 0

    def save_results(self, result_dir: str) -> None:
        """保存规则事件到 JSON（子类可覆盖）.

        Args:
            result_dir: 结果目录路径.
        """
        pass


class FlowRule(BaseRule):
    """流程类制度基类, 统一管理 FLOW_STARTED / FLOW_ENDED 生命周期与状态字段."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        """初始化流程状态.

        Args:
            config: 制度配置字典, 可为 None.
        """
        self._config = config or {}
        self._event_bus_middleware: EventBusMiddleware | None = None
        self._active = False
        self._flow_id = 0
        self._flow_counter = 0
        self._flow_start_sec: float = 0.0

    def _begin_flow(
        self,
        timestamp: float,
        extra: dict[str, Any] | None = None,
    ) -> int:
        """激活流程并发布 FLOW_STARTED 事件.

        Args:
            timestamp: 流程开始时间（秒）.
            extra: 附加到 FLOW_STARTED 载荷的制度专属字段.

        Returns:
            新分配的流程 ID.
        """
        from runtime.event_bus import EventTopic

        self._active = True
        self._flow_id = self._next_flow_id()
        self._flow_start_sec = timestamp

        payload: dict[str, Any] = {
            "flow_id": self._flow_id,
            "flow_type": self.name(),
            "flow_start_sec": timestamp,
        }
        if extra:
            payload.update(extra)

        if self._event_bus_middleware:
            self._event_bus_middleware.publish(EventTopic.FLOW_STARTED, payload, timestamp=timestamp)
        return self._flow_id

    def _finish_flow(
        self,
        timestamp: float,
        source: str = "unknown",
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """结束当前流程、发布 FLOW_ENDED 事件并重置活跃标记.

        Args:
            timestamp: 流程结束时间（秒）.
            source: 结束来源标识.
            extra: 附加到 FLOW_ENDED 载荷的制度专属字段.

        Returns:
            构建好的流程字典; 无活跃流程时返回 None.
        """
        from runtime.event_bus import EventTopic

        if not self._active:
            return None

        flow: dict[str, Any] = {
            "flow_id": self._flow_id,
            "flow_type": self.name(),
            "flow_start_sec": self._flow_start_sec,
            "flow_end_sec": timestamp,
            "flow_continue_sec": round(timestamp - self._flow_start_sec, 2),
            "end_source": source,
        }
        if extra:
            flow.update(extra)

        if self._event_bus_middleware:
            self._event_bus_middleware.publish(EventTopic.FLOW_ENDED, flow, timestamp=timestamp)

        self._active = False
        self._flow_id = 0
        return flow


class RuleRegistry:
    """制度注册表 — 自动发现并管理所有制度."""

    def __init__(self) -> None:
        """初始化制度注册表."""
        self._rules: dict[str, BaseRule] = {}

    def register(self, rule: BaseRule) -> None:
        """注册制度到注册表.

        Args:
            rule: 制度实例，以 name() 为键.
        """
        self._rules[rule.name()] = rule
        logger.info(f"注册制度: {rule.name()}")

    def discover(self, config: dict[str, Any] | None = None) -> None:
        """扫描 rules/ 子目录，动态加载规则.

        Args:
            config: 全局配置字典; `rules.params.<制度名>` 会传给该制度的
                register() 作为阈值配置（register 支持无参时自动降级）.
        """
        try:
            package = importlib.import_module("rules")
            package_path = os.path.dirname(package.__file__)
            params_map = ((config or {}).get("rules") or {}).get("params") or {}

            for _, name, _ in pkgutil.iter_modules([package_path]):
                if name in ("rule_base", "flow_recorder"):
                    continue
                try:
                    module = importlib.import_module(f"rules.{name}")
                    if hasattr(module, "register"):
                        rule_params = params_map.get(name) or params_map.get(name.removesuffix("_rule"))
                        rule = self._build_rule(module, rule_params)
                        self._rules[rule.name()] = rule
                        logger.info(f"发现制度: {rule.name()}")
                except Exception as error:
                    logger.error(f"加载制度 {name} 失败: {error}", exc_info=True)

        except Exception as error:
            logger.error(f"扫描制度目录失败: {error}", exc_info=True)

    @staticmethod
    def _build_rule(module, params: dict[str, Any] | None) -> BaseRule:
        """按 register() 签名构造制度实例，兼容无参 register.

        Args:
            module: 制度模块（需带 register 属性）.
            params: 该制度在 `rules.params` 下的配置段，可为 None.

        Returns:
            制度实例.
        """
        register = module.register
        try:
            positional = [
                param
                for param in inspect.signature(register).parameters.values()
                if param.kind in (param.POSITIONAL_ONLY, param.POSITIONAL_OR_KEYWORD)
            ]
            accepts_config = bool(positional)
        except (TypeError, ValueError):
            accepts_config = False
        return register(params or {}) if accepts_config else register()

    @property
    def rules(self) -> dict[str, BaseRule]:
        """返回已注册制度字典的浅拷贝.

        Returns:
            制度名称到制度实例的浅拷贝映射.
        """
        return dict(self._rules)

    def get_rule(self, name: str) -> BaseRule | None:
        """按名称获取制度实例.

        Args:
            name: 制度名称.

        Returns:
            匹配的制度实例；未注册时返回 None.
        """
        return self._rules.get(name)

    def save_all_results(self, result_dir: str) -> None:
        """对全部制度执行收尾 finalize 并保存各自产物.

        Args:
            result_dir: 结果目录路径.
        """
        for rule in self._rules.values():
            try:
                flow = rule.finalize()
                if flow:
                    logger.info(f"制度 {rule.name()} finalize 关闭流程 flow_id={flow.get('flow_id')}")
            except Exception as error:
                logger.error(f"制度 {rule.name()} finalize 失败: {error}", exc_info=True)
            try:
                rule.save_results(result_dir)
            except Exception as error:
                logger.error(
                    f"制度 {rule.name()} save_results 失败: {error}",
                    exc_info=True,
                )
