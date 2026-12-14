"""运行时中间件层（runtime）.

提供跨进程通信与多源流对齐中间件：
- EventBusMiddleware / EventTopic：基于 Redis Stream 的发布/订阅事件总线
- InferenceStreamMiddleware：推理子进程只写端（进度、快照、事件与完成信号）
- InferenceSyncMiddleware：Web 侧多源时间轴对齐与按序聚合推送中间件
- VisEncoderMiddleware：ffmpeg fMP4 转封装与按 box 边界切片推流中间件
"""

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "EventBusMiddleware": ("runtime.event_bus", "EventBusMiddleware"),
    "EventTopic": ("runtime.event_bus", "EventTopic"),
    "InferenceStreamMiddleware": ("runtime.inference_stream", "InferenceStreamMiddleware"),
    "InferenceSyncMiddleware": ("runtime.inference_sync", "InferenceSyncMiddleware"),
    "VisEncoderMiddleware": ("runtime.vis_encoder", "VisEncoderMiddleware"),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    """按需延迟导入运行时中间件公开符号."""
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    value = getattr(import_module(module_name), attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    """返回包含延迟导出符号在内的模块属性列表."""
    return sorted(list(globals().keys()) + __all__)
