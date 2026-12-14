# 运行时中间件层协作指南（`runtime`）

全局铁律与编码规范见 [AGENTS.md](../AGENTS.md)；契约详情见 [README.md](README.md)。

## 域内硬约束

- **依赖边界**：[.importlinter](../.importlinter) 禁止 `runtime` 导入 `perception`/`rules`/`evaluation`/`interfaces`/`orchestrator` 及任何重依赖；`runtime/__init__.py` 保持 PEP 562 延迟导出。
- **中间件权威命名与协议冻结**：全链路统一使用 `EventBusMiddleware`、`InferenceStreamMiddleware`、`InferenceSyncMiddleware`、`VisEncoderMiddleware` 及对应 `*_middleware` 变量名；`EventTopic`、Redis 键与 JSON 协议字段键（[API.md](../API.md)）禁止改动。
- **三条时间轴隔离**：严禁混用 `local_sec`、`global_sec` 与 `now`。
- **类型与 TDD**：全目录受 `ty check` 校验；改对齐水位、事件总线或 MP4 box 切片逻辑前先在 [tests/test_runtime_middleware.py](../tests/test_runtime_middleware.py) 补 `FakeRedis` 离线单测。

## 局部验证

```bash
uv run --no-sync ty check runtime
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_runtime_middleware.py -v
```
