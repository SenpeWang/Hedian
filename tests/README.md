# 测试套件总览（`tests`）

## 定位与职责边界

`tests/` 基于 Python 标准库 `unittest` 分为**单元测试（`tests/test_*.py`）**与**端到端逻辑集成测试（`tests/integration/`）**两层：前者聚焦单模块算法与状态机边界，后者验证多模块跨边界串联协同（详细见 [integration/README.md](integration/README.md)）。全部用例均可在**无 GPU、无模型权重、无 Redis 服务、无 `cv2`/`torch`** 的环境中毫秒级执行；依赖真实硬件推流的联调不在本目录覆盖范围。

## 目录

```text
tests/
├── __init__.py                         # 单元测试包标记
├── helpers.py                          # ensure_redis_stub / ensure_fastapi_stub / FakeEventBus / FakeRedis / FakeWebSocket / AsyncLoopRunner
├── test_infra.py                       # ConfigManager / PathConfig / 几何 / 场景加载 / 原子落盘 / 日志去重 / infra 延迟导出
├── test_runtime_middleware.py          # EventBusMiddleware / InferenceStreamMiddleware / InferenceSyncMiddleware / VisEncoderMiddleware / runtime 延迟导出
├── test_orchestrator.py                # expected_sources / CUDA 环境 / PipelineOrchestrator 启停强杀与评估取消收尾单测
├── test_rules.py                       # RuleRegistry / FlowEventRecorder / 五大规程状态机契约（含超时与负向边界）
├── test_identity_and_gaze.py           # StationMonitor / RoleLock / GazeAttentionChecker / 场景加载
├── test_behavior_utils.py              # 几何距离 / IoU / PoseTools / PoseEMAFilter / judge_pointing
├── test_voice_pipeline.py              # SentenceAssembler / 纠错与设备码 / 词序不变量 / PcmRing / SilenceVad / FixedWindow
├── test_evaluation_and_interfaces.py   # QwenEvaluator / FlowDataExtractor 取消 / FlowEvaluationManager 跨库透传与取消 / WSHandler / create_app 离线单测
├── test_check_no_comments.py           # tools/check_no_comments.py 多语言词法检查回归单测
├── test_check_docs.py                  # tools/check_docs.py 文档、EventTopic/路由/Redis 双向对齐、反引号路径、SVG 与零豁免 --strict 单测
├── test_import_contracts.py            # .importlinter 架构分层与纯逻辑重依赖隔离契约单元测试
└── integration/                        # 端到端跨模块逻辑集成测试套件（独立 discover，详见 integration/README.md）
```

## 测试原则与编写约定

- **契约优先防耦合**：优先通过公开接口、发布事件或落盘 JSON 验证业务行为，避免针对内部私有属性做易碎断言，亦不得为通过测试而删除用例或放宽断言。
- **轻量环境隔离**：禁止在 `tests/` 中引入 `torch`、`cv2`、`ultralytics` 等重依赖；需模拟跨进程行为时复用 `tests/helpers.py` 提供的轻量替身。
- **规范同步**：测试代码同样受 [check_no_comments.py](../tools/check_no_comments.py) 与 [命名规范.md](../命名规范.md) 约束（零 `#` 普通注释，使用 docstring 概括意图）。

## 本地验证

仅依赖 Python 3.10+、`PyYAML` 与 `numpy`：

```bash
uv run --no-sync python -m unittest discover -s tests -v
uv run --no-sync python -m unittest discover -s tests/integration -v
```

按单个测试模块执行：

```bash
uv run --no-sync python -m unittest tests/test_rules.py -v
uv run --no-sync python -m unittest tests/test_check_docs.py -v
```
