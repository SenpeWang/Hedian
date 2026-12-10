"""核心框架层.

提供所有业务模块共用的基础设施: 消息总线与主题常量、全局配置、
推理流写入端与同步中间件、模块基类、日志系统与路径配置.
"""

from importlib import import_module
from typing import Any, Dict, List, Tuple

_EXPORTS: Dict[str, Tuple[str, str]] = {
    "EventBus": ("core.event_bus", "EventBus"),
    "EventTopic": ("core.event_bus", "EventTopic"),
    "ConfigManager": ("core.config_manager", "ConfigManager"),
    "InferenceStream": ("core.inference_stream", "InferenceStream"),
    "InferenceSync": ("core.inference_sync", "InferenceSync"),
    "BaseModule": ("core.base_module", "BaseModule"),
    "setup_logger": ("core.logger", "setup_logger"),
    "add_root_file_handler": ("core.logger", "add_root_file_handler"),
    "PathConfig": ("core.path_manager", "PathConfig"),
    "write_json_atomic": ("core.base_storage", "write_json_atomic"),
    "point_in_polygon": ("core.geometry", "point_in_polygon"),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    """按需延迟导入核心层公开符号, 避免轻量调用链提前加载重依赖."""
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    value = getattr(import_module(module_name), attr_name)
    globals()[name] = value
    return value


def __dir__() -> List[str]:
    """返回包含延迟导出符号在内的模块属性列表."""
    return sorted(list(globals().keys()) + __all__)
