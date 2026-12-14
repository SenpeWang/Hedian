# 多模态感知层（`perception`）

## 定位与职责边界

`perception/` 承载全部音视频多模态感知能力，全部感知模块继承 [base_module.py](base_module.py) 的 `BaseModule` 模板基类，通过注入的 `EventBusMiddleware`、`InferenceStreamMiddleware` 与 `PathConfig` 与外部解耦。**禁止向上依赖** `rules/`、`evaluation/`、`interfaces/` 或 `orchestrator/`。

## 目录

```text
perception/
├── __init__.py     # PEP 562 延迟导出 BaseModule 与四大感知模块入口类
├── base_module.py  # BaseModule：感知模块生命周期模板与 source 上报契约
├── types.py        # VALID_IDENTITIES 与 STrack 共享跟踪领域实体（零 CV/GPU 重依赖）
├── tracker/        # 正面视角多目标检测、OC-SORT 跟踪与宿主内嵌调度
├── gaze/           # 头部检测、Gazelle ONNX 视线估计、ROI 分类与离盘告警
├── identity/       # InsightFace 人脸锁定与工位在岗 / 离岗防抖状态机
├── behavior/       # 正面举手检测与操作盘手指屏幕 / 文件识别
└── voice/          # 流式音频采集、在线切片、Qwen3-ASR 转录与保护词成句
```

## 进程与内嵌拓扑

- **GPU 0（`TrackerModule` 进程）**：独占目标检测与 OC-SORT 跟踪，在同进程内复用前向结果驱动 `GazeModule`、`HandRaiser` 与默认内嵌的 `IdentityMonitor`（`identity.embedded: true`）。
- **GPU 1（`BehaviorModule` 与 `VoiceModule` 进程）**：`BehaviorModule` 处理 `camPOP` 指屏/指文件识别；`VoiceModule` 保持对全部视觉子包零依赖，专注音频流式识别与词序输出。
- **共享域类型解耦**：`perception/types.py` 提供纯 `numpy` 版的 `STrack` 与 `VALID_IDENTITIES`，彻底消除 `perception.behavior -> perception.tracker` 横向穿刺。

## 子包文档导航

- [tracker/README.md](tracker/README.md)
- [gaze/README.md](gaze/README.md)
- [identity/README.md](identity/README.md)
- [behavior/README.md](behavior/README.md)
- [voice/README.md](voice/README.md)

## 本地验证

```bash
uv run --no-sync python -m unittest tests/test_behavior_utils.py tests/test_identity_and_gaze.py tests/test_voice_pipeline.py -v
```
