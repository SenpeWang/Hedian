# 接口层协作指南（`interfaces`）

全局铁律与编码规范见 [AGENTS.md](../AGENTS.md)；路由与转发详情见 [README.md](README.md)。

## 域内硬约束

- **依赖隔离**：[.importlinter](../.importlinter) 禁止 `interfaces` 导入 `perception`/`rules`/`evaluation`/`orchestrator` 及重依赖。
- **协议与 Redis 隔离**：HTTP 路由、Range 206 视频流、WS 二进制 2 字节帧头与 JSON 键严格冻结（[API.md](../API.md)）；`/start` 与 `/reset` 执行 `flushdb()`，严禁破坏 `--port` 与 `--redis-db` 多实例隔离；静态托管依赖 `frontend/dist/`。
- **类型与 TDD**：全目录受 `ty check` 校验；路由装配、补发快照或转发逻辑变更先在 [tests/test_evaluation_and_interfaces.py](../tests/test_evaluation_and_interfaces.py) 与 [tests/integration/test_ws_push_and_vis_stream.py](../tests/integration/test_ws_push_and_vis_stream.py) 补单测。

## 局部验证

```bash
uv run --no-sync ty check interfaces
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_evaluation_and_interfaces.py tests/integration/test_ws_push_and_vis_stream.py -v
```
