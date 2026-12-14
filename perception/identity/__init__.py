"""人员身份与在岗监控模块（独立进程运行）：检测 + 跟踪 + 人脸身份锁定 + 在岗/离岗判定."""

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "IdentityModule": ("perception.identity.identity_module", "IdentityModule"),
    "RoleLock": ("perception.identity.role_lock", "RoleLock"),
    "FaceRecognizer": ("perception.identity.face_recognizer", "FaceRecognizer"),
    "face_distance": ("perception.identity.face_recognizer", "face_distance"),
    "StationMonitor": ("perception.identity.station_state", "StationMonitor"),
    "point_in_polygon": ("perception.identity.station_state", "point_in_polygon"),
    "IdentityStorage": ("perception.identity.storage_identity", "IdentityStorage"),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    """按需延迟导入身份模块公开符号."""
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
