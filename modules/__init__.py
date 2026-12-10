"""业务模块层.

包含所有业务模块：
- voice: 语音模块（语音转文字 + 意图分类）
- tracker: 多目标跟踪模块（目标检测 + 跟踪 + 举手检测）
- gaze: 注视检测模块（内嵌在 Tracker 进程中运行）
- identity: 人员身份与工位在岗监控模块
- behavior: 行为检测模块（手指屏幕检测）

所有模块继承 BaseModule，实现统一接口。
"""

from importlib import import_module
from typing import Any, Dict, List, Tuple

_EXPORTS: Dict[str, Tuple[str, str]] = {
    "VoiceModule": ("modules.voice.voice_module", "VoiceModule"),
    "TrackerModule": ("modules.tracker.tracker_module", "TrackerModule"),
    "BehaviorModule": ("modules.behavior.behavior_module", "BehaviorModule"),
    "IdentityModule": ("modules.identity.identity_module", "IdentityModule"),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    """按需延迟导入业务模块入口类."""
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
