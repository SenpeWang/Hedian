# 单元测试套件（`tests`）

`tests/` 提供基于 Python 标准库 `unittest` 的离线纯逻辑单元测试，用于验证规程状态机、身份与离岗防抖、语音切片组装、行为几何与手势、核心原子存储及静态门禁脚本。所有用例均可在**无 GPU、无模型权重、无 Redis 服务、无 `cv2`/`torch`** 的环境中毫秒级执行；需要模型推理、音视频编解码或全栈联调的端到端验证不在本目录覆盖范围。

## 目录

```text
tests/
├── __init__.py                 # 测试包标记
├── helpers.py                  # ensure_redis_stub / FakeEventBus / FakeRedis 轻量替身
├── test_core.py                # ConfigManager / PathConfig / point_in_polygon / Storage / InferenceStream / _read_box / 延迟导出
├── test_rules.py               # RuleRegistry / FlowEventRecorder / 全部 5 条制度状态机
├── test_identity_and_gaze.py   # StationMonitor / RoleLock / GazeAttentionChecker / load_scene
├── test_behavior_utils.py      # 几何距离 / IoU / PoseTools / PoseEMAFilter / judge_pointing
├── test_voice_pipeline.py      # SentenceAssembler / 保护词辅助 / SilenceVadSegmenter / FixedWindowSegmenter
├── test_check_no_comments.py   # tools/check_no_comments.py 多语言词法检查单测
└── test_check_docs.py          # tools/check_docs.py 文档一致性、SVG 规范与 PR 提醒单测
```

## 运行方式

仅需标准库、`PyYAML` 与 `numpy`：

```bash
python3 -m unittest discover -s tests -v
```

按单个测试文件执行：

```bash
python3 -m unittest tests/test_rules.py -v
python3 -m unittest tests/test_voice_pipeline.py -v
```

## 编写约定

- 测试文件同样受 [check_no_comments.py](../tools/check_no_comments.py) 约束：**禁止出现 `#` 普通注释**，使用 docstring 说明测试意图。
- 命名遵循 [命名规范.md](../命名规范.md)（避免单字母与禁用别名），并优先通过公开接口、发布事件或落盘文件断言行为，减少对内部私有属性的耦合。
- 新增测试文件须以 `test_*.py` 命名，并确保在 CI 环境（[.github/workflows/lint.yml](../.github/workflows/lint.yml)）中无需外部服务即可通过。
