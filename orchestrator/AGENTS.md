# 应用编排层协作指南（`orchestrator`）

全局铁律与编码规范见 [AGENTS.md](../AGENTS.md)；编排链路见 [README.md](README.md)。

## 域内硬约束

- **懒加载重库**：严禁在 `orchestrator/` 模块顶层导入 `cv2`、`torch`、`uvicorn` 或 `perception.*`，须在对应进程入口或探测函数内延迟导入，确保离线单测与 `ty check` 零重依赖运行。
- **GPU 与多实例隔离**：严格按 `app.gpu_map` 与 `CUDA_VISIBLE_DEVICES` 拉起子进程（禁止 CPU 回退）；透传 `--port` 与 `--redis-db` 保障多实例隔离。
- **类型与 TDD**：全目录受 `ty check` 校验；子进程拉起、清库或收尾回调变更先在 [tests/test_orchestrator.py](../tests/test_orchestrator.py) 补离线替身单测。

## 局部验证

```bash
uv run --no-sync ty check orchestrator
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_orchestrator.py -v
```
