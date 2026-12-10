# 感知层模块（`modules`）

`modules/` 实现多模态感知与特征提取，各子模块继承 [BaseModule](../core/base_module.py) 并通过 `EventBus` 与 `InferenceStream` 向规则层和前端输出事件、状态与标注视频流。本目录不负责规程状态机聚合或大模型评估。

## 子模块导航

| 子模块 | 负责视角 / 信号 | 运行方式 | 文档 |
|---|---|---|---|
| `tracker/` | `camFRONT` 人员检测、多目标跟踪、距离监控与调度 | 独立子进程 | [tracker/README.md](tracker/README.md) |
| `gaze/` | `camFRONT` 头部检测、视线估计、ROI 分类与离盘告警 | 内嵌于 `TrackerModule` | [gaze/README.md](gaze/README.md) |
| `identity/` | 人脸身份锁定与工位在岗/离岗判定 | 默认内嵌于 `TrackerModule`（`identity.embedded=true`），可切独立进程 | [identity/README.md](identity/README.md) |
| `behavior/` | `camPOP` 手指屏幕/文件检测；`camFRONT` 举手检测（`HandRaiser`） | `BehaviorModule` 独立子进程；`HandRaiser` 内嵌于 `TrackerModule` | [behavior/README.md](behavior/README.md) |
| `voice/` | 音频流增量读取、VAD/固定窗切片、ASR 转录与跨段成句 | 独立子进程 | [voice/README.md](voice/README.md) |

## 统一生命周期与延迟导出

- `BaseModule.start(video_path, run_id)` 按 `initialize() -> process_video() -> save_results()` 执行，并自动响应 `EventTopic.SAVE_KEY_MOMENTS` 提前落盘关键事件。
- `modules/__init__.py` 与各子模块 `__init__.py` 均采用 PEP 562 延迟导入，避免轻量脚本或单元测试导入纯逻辑子模块时加载 `torch`、`cv2`、`ultralytics` 等重依赖。

```python
from modules import VoiceModule, TrackerModule, BehaviorModule, IdentityModule
```

具体配置项见根 [config.yaml](../config.yaml) 的 `modules.*` 及各子模块配置段；全量测试说明见 [tests/README.md](../tests/README.md)。
