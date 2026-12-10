"""注视检测模块（独立实现，Tracker 调用）：头部检测、注视推断、ROI 分类、可视化."""

from importlib import import_module
from typing import Any, Dict, List, Tuple

_EXPORTS: Dict[str, Tuple[str, str]] = {
    "GazeModule": ("modules.gaze.gaze_module", "GazeModule"),
    "HeadDetector": ("modules.gaze.head_detector", "HeadDetector"),
    "GazeEstimator": ("modules.gaze.gaze_estimator", "GazeEstimator"),
    "ROIClassifier": ("modules.gaze.roi_classifier", "ROIClassifier"),
    "GazeStorage": ("modules.gaze.storage_gaze", "GazeStorage"),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    """按需延迟导入注视模块公开符号."""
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
