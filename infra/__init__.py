"""基础设施层（infra）.

提供跨层共享的无重依赖底座能力：配置加载、路径解析、原子落盘、
纯标准库几何工具、统一日志、Redis 连接池与机室场景配置.
"""

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "ConfigManager": ("infra.config_manager", "ConfigManager"),
    "PathConfig": ("infra.path_manager", "PathConfig"),
    "BaseStorage": ("infra.base_storage", "BaseStorage"),
    "write_json_atomic": ("infra.base_storage", "write_json_atomic"),
    "Point": ("infra.geometry", "Point"),
    "Polygon": ("infra.geometry", "Polygon"),
    "point_in_polygon": ("infra.geometry", "point_in_polygon"),
    "setup_logger": ("infra.logger", "setup_logger"),
    "add_root_file_handler": ("infra.logger", "add_root_file_handler"),
    "redirect_file_logger": ("infra.logger", "redirect_file_logger"),
    "get_redis_client": ("infra.redis_conn", "get_redis_client"),
    "IDENTITIES": ("infra.scene_config", "IDENTITIES"),
    "SceneConfig": ("infra.scene_config", "SceneConfig"),
    "load_scene": ("infra.scene_config", "load_scene"),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    """按需延迟导入基础设施层公开符号, 避免轻量调用链提前加载冗余依赖."""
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
