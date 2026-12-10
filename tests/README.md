# 单元测试套件（`tests`）

## 定位与职责边界

`tests/` 基于 Python 标准库 `unittest` 提供全仓**离线纯逻辑单元测试**，聚焦规程状态机、身份与离岗防抖、语音切片组装、行为几何手势、核心原子存储与静态门禁工具的契约验证。所有用例均运行于**无 GPU、无模型权重、无 Redis 实例、无 `cv2`/`torch`** 的纯 CPU 环境；涉及真实模型推理与双路媒体联调的端到端验收不在本目录范畴。

## 目录

```text
tests/
├── __init__.py                 # 测试包标记
├── helpers.py                  # ensure_redis_stub / FakeEventBus / FakeRedis 轻量测试替身
├── test_core.py                # 配置加载 / PathConfig / 几何 / 原子存储 / InferenceStream / VisEncoder / 延迟导出
├── test_rules.py               # RuleRegistry / FlowEventRecorder / 五大规程状态机契约
├── test_identity_and_gaze.py   # StationMonitor / RoleLock / GazeAttentionChecker / 场景加载
├── test_behavior_utils.py      # 几何距离 / IoU / PoseTools / PoseEMAFilter / judge_pointing
├── test_voice_pipeline.py      # SentenceAssembler / 保护词辅助 / SilenceVad / FixedWindow 切片
├── test_check_no_comments.py   # tools/check_no_comments.py 多语言词法检查回归单测
└── test_check_docs.py          # tools/check_docs.py 文档、SVG 规范、--working-tree 与 PR diff 提醒单测
```

## 测试原则与编写约定

- **契约优先防耦合**：优先通过公开接口、发布事件或落盘 JSON 验证业务行为，避免针对内部私有属性做易碎断言，亦不得为通过测试而删除用例或放宽断言。
- **轻量环境隔离**：禁止在 `tests/` 中引入 `torch`、`cv2`、`ultralytics` 等重依赖；需模拟跨进程行为时复用 `tests/helpers.py` 提供的轻量替身。
- **规范同步**：测试代码同样受 [check_no_comments.py](../tools/check_no_comments.py) 与 [命名规范.md](../命名规范.md) 约束（零 `#` 普通注释，使用 docstring 概括意图）。

## 本地验证

仅依赖 Python 3.10+、`PyYAML` 与 `numpy`：

```bash
python3 -m unittest discover -s tests -v
```

按单个测试模块执行：

```bash
python3 -m unittest tests/test_rules.py -v
python3 -m unittest tests/test_check_docs.py -v
```
