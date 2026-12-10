"""行为检测模块：举手（tracker 调用）+ 手指屏幕/文件检测（camPOP）."""

from importlib import import_module
from typing import Any, Dict, List, Tuple

_EXPORTS: Dict[str, Tuple[str, str]] = {
    "BehaviorModule": ("modules.behavior.behavior_module", "BehaviorModule"),
    "HandRaiser": ("modules.behavior.hand_raiser", "HandRaiser"),
    "FingerScreenDetector": ("modules.behavior.screen_detector", "FingerScreenDetector"),
    "FingerFileDetector": ("modules.behavior.file_detector", "FingerFileDetector"),
    "BehaviorStorage": ("modules.behavior.storage_behavior", "BehaviorStorage"),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    """按需延迟导入行为检测模块公开符号."""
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
