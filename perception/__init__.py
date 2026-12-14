"""多模态感知层（perception）.

包含所有多模态感知业务模块：
- voice: 语音模块（流式语音识别 + 保护词成句）
- tracker: 多目标跟踪模块（检测 + 跟踪 + 宿主内嵌调度）
- gaze: 注视检测模块（内嵌于 Tracker 进程运行）
- identity: 人员身份与工位在岗监控模块
- behavior: 行为检测模块（举手与操作盘指向检测）

所有模块继承 BaseModule，通过运行时中间件与基础设施通信。
"""

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "BaseModule": ("perception.base_module", "BaseModule"),
    "VoiceModule": ("perception.voice.voice_module", "VoiceModule"),
    "TrackerModule": ("perception.tracker.tracker_module", "TrackerModule"),
    "BehaviorModule": ("perception.behavior.behavior_module", "BehaviorModule"),
    "IdentityModule": ("perception.identity.identity_module", "IdentityModule"),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    """按需延迟导入多模态感知层公开符号."""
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
