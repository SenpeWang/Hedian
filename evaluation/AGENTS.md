# 合规评估层协作指南（`evaluation`）

全局铁律与编码规范见 [AGENTS.md](../AGENTS.md)；评估链路见 [README.md](README.md)。

## 域内硬约束

- **保护区红线**：未经明确指令，严禁修改 [qwen_evaluator.py](qwen_evaluator.py) 的评估 Prompt 模板、模型选型与推理参数（已排除出 `ruff format`）。
- **依赖与显存隔离**：[.importlinter](../.importlinter) 禁止导入 `perception`/`rules`/`interfaces`/`orchestrator`；大模型仅在独立 GPU 子进程加载并强制 `HF_HUB_OFFLINE=1`，退出即释放显存；流式报告经 `direct_fn` 受播放时钟门控直推 WS（[API.md](../API.md)）。
- **类型与 TDD**：`flow_data_extractor.py` 与 `flow_evaluation_manager.py` 受 `ty check` 校验；编排或门控改动先在 [tests/test_evaluation_and_interfaces.py](../tests/test_evaluation_and_interfaces.py) 与 [tests/integration/test_eval_playback_gating.py](../tests/integration/test_eval_playback_gating.py) 补单测。

## 局部验证

```bash
uv run --no-sync ty check evaluation/flow_data_extractor.py evaluation/flow_evaluation_manager.py
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_evaluation_and_interfaces.py tests/integration/test_eval_playback_gating.py -v
```
