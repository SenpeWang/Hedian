# 合规评估层协作指南（`evaluation`）

全局铁律、PR 审查与编码总则见 [根 AGENTS.md](../AGENTS.md)；证据抽取与显存隔离链路见 [README.md](README.md)。

## 保护区与架构隔离红线

- **Prompt 与模型保护区**：未经用户明确指令，严禁修改 [qwen_evaluator.py](qwen_evaluator.py) 中的合规评估 Prompt 模板、模型选型与推理参数；该文件已从 `ruff format` 排除，提交前须核对零误改。
- **依赖边界**：[.importlinter](../.importlinter) 禁止 `evaluation` 导入 `modules`、`rules`、`web`。
- **显存与离线隔离**：大模型仅在独立 GPU 子进程中加载并强制 `HF_HUB_OFFLINE=1`，进程退出即释放全部显存；流式报告经 `direct_fn` 受前端播放时钟门控直推 WebSocket（协议见 [API.md](../API.md)）。

## 强类型、TDD 与风格

- `flow_data_extractor.py` 与 `flow_evaluation_manager.py` 受 `ty check` 强类型检查。
- 修改证据窗口抽取、播放门控或报告持久化逻辑前，先在 [tests/test_evaluation_and_web.py](../tests/test_evaluation_and_web.py) 与 [tests/integration/test_eval_playback_gating.py](../tests/integration/test_eval_playback_gating.py) 编写离线单测。
- 逻辑段间留空行；禁止使用 `data`、`info`、`result`、`tmp` 等泛化变量名（如使用 `extracted_events`、`eval_report`）。

## 局部验证

```bash
uv run --no-sync ty check evaluation/flow_data_extractor.py evaluation/flow_evaluation_manager.py
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_evaluation_and_web.py tests/integration/test_eval_playback_gating.py -v
```
