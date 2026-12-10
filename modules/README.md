# 多模态感知层（`modules`）

## 定位与职责边界

`modules/` 实现双路音视频的多模态感知与特征提取。全部感知模块继承 [BaseModule](../core/base_module.py)，仅通过 `EventBus` 与 `InferenceStream` 向规程引擎与前端输出结构化事件、快照和标注视频流；**不负责**规程状态机聚合、大模型评估或 HTTP 路由。

## 目录与子模块拓扑

| 子模块 | 负责视角与信号 | 运行形态与默认 GPU | 详细文档 |
|---|---|---|---|
| `tracker/` | `camFRONT` 人员检测、多目标跟踪、距离监控与调度 | 独立子进程（`GPU 0`） | [tracker/README.md](tracker/README.md) |
| `gaze/` | `camFRONT` 头部检测、视线估计、ROI 关注与离盘告警 | 内嵌于 `TrackerModule`（`GPU 0`） | [gaze/README.md](gaze/README.md) |
| `identity/` | 人脸身份锁定与工位在岗/离岗状态判定 | 默认内嵌于 `TrackerModule`，支持独立进程 | [identity/README.md](identity/README.md) |
| `behavior/` | `camPOP` 指屏/指文件识别；`camFRONT` 举手（`HandRaiser`） | `BehaviorModule` 独立子进程（`GPU 1`）；`HandRaiser` 内嵌 `Tracker` | [behavior/README.md](behavior/README.md) |
| `voice/` | `camFRONT` 音轨增量拉流、在线切片、ASR 转写与跨段成句 | 独立子进程（`GPU 1`） | [voice/README.md](voice/README.md) |

## 统一生命周期与延迟导出

- **统一模板**：`BaseModule.start(video_path, run_id)` 依次执行 `initialize() -> process_video() -> save_results()`，响应 `EventTopic.SAVE_KEY_MOMENTS` 提前落盘关键时刻，并内置父进程存活守护防止孤儿进程残留显存。
- **PEP 562 延迟导出**：`modules/__init__.py` 与全部子包 `__init__.py` 仅在属性访问时加载实现类，避免纯逻辑工具与离线单测拉起 `torch`、`cv2`、`ultralytics` 等重依赖：

```python
from modules import VoiceModule, TrackerModule, BehaviorModule, IdentityModule
```

## 生产运维与降级策略

- **按模块启停与对齐自动剔除**：在 [config.yaml](../config.yaml) 的 `modules.*` 关闭任意感知模块时，系统不会拉起对应推理进程，并自动将其从 `expected_sources` 剔除，不阻塞 `global_sec` 推进与流水线完结。
- **单卡部署**：将 `app.gpu_map` 中 `"1"` 统一改为 `"0"` 即可全部运行于单卡（需留意显存容量并视情况关闭部分高耗模块）。

## 本地验证

```bash
python3 -m compileall -q modules
python3 -m unittest discover -s tests -v
```
