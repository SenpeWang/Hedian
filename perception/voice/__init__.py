"""语音模块：Qwen3-ASR 语音转文字 + 意图分类 + 结果保存."""

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    "VoiceModule": ("perception.voice.voice_module", "VoiceModule"),
    "SpeechTranscriber": ("perception.voice.speech_transcriber", "SpeechTranscriber"),
    "VoiceStorage": ("perception.voice.storage_voice", "VoiceStorage"),
}

__all__ = list(_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    """按需延迟导入语音模块公开符号."""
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
