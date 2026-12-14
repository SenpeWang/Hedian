# 多模态感知层协作指南（`perception`）

全局铁律与编码规范见 [AGENTS.md](../AGENTS.md)；子包见 [README.md](README.md)（[tracker](tracker/README.md) · [gaze](gaze/README.md) · [identity](identity/README.md) · [behavior](behavior/README.md) · [voice](voice/README.md)）。

## 域内硬约束

- **通信与依赖边界**：继承 `BaseModule`，只通过注入的 `EventBusMiddleware`、`InferenceStreamMiddleware`、`PathConfig` 通信；[.importlinter](../.importlinter) 禁止导入 `rules`/`evaluation`/`interfaces`/`orchestrator`，`perception.voice` 禁止依赖任何视觉子包，`perception.behavior` 禁止依赖 `perception.tracker`。
- **纯逻辑隔离与延迟导出**：`perception/types.py` 与 `perception/identity/station_state.py` 严禁引入重依赖；`perception/__init__.py` 与全部子包 `__init__.py` 保持 PEP 562 延迟导出。
- **并发与时序不变量**：双进程写 `behavior_key_moments.json` 须经 `BehaviorStorage` 文件锁；语音流式进度按已解码段结束时间上报，`process_transcribed_words()` 严格按关键词句内实际位置排序。
- **TDD 落点**：纯逻辑算法改动先在 [tests/test_behavior_utils.py](../tests/test_behavior_utils.py)、[tests/test_identity_and_gaze.py](../tests/test_identity_and_gaze.py)、[tests/test_voice_pipeline.py](../tests/test_voice_pipeline.py) 及 [tests/integration/](../tests/integration/README.md) 补离线用例。

## 局部验证

```bash
uv run --no-sync python -m compileall -q perception
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_behavior_utils.py tests/test_identity_and_gaze.py tests/test_voice_pipeline.py -v
```
