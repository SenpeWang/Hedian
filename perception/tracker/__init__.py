"""多目标跟踪模块：YOLO 检测 + OC-SORT/ByteTrack 跟踪 + 举手检测."""

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "TrackerModule": ("perception.tracker.tracker_module", "TrackerModule"),
    "ObjectDetector": ("perception.tracker.object_detector", "ObjectDetector"),
    "MultiObjectTracker": ("perception.tracker.multi_object_tracker", "MultiObjectTracker"),
    "TrackerStorage": ("perception.tracker.storage_tracker", "TrackerStorage"),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    """按需延迟导入跟踪模块公开符号."""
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
