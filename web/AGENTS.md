# Web 服务层协作指南（`web`）

全局铁律、PR 审查与编码总则见 [根 AGENTS.md](../AGENTS.md)；路由与视觉流转发详情见 [README.md](README.md)。

## 本层边界与协议红线

- **依赖隔离**：[.importlinter](../.importlinter) 禁止 `web` 导入 `modules`、`rules`、`evaluation` 及音视频/深度学习重依赖。
- **协议冻结**：严禁擅自更改 HTTP 路由、Range 206 视频流语义、WS 文本/二进制帧头（2 字节 `channel + type`）与 JSON 字段名（权威契约见 [API.md](../API.md)）。
- **多实例 Redis 隔离**：`/start` 与 `/reset` 会执行 `flushdb()`，禁止破坏按 `--port` 与 `--redis-db` 隔离的运行约定；静态托管依赖 `frontend/dist/`。

## 强类型、TDD 与风格

- 全目录受 `ty check` 校验，FastAPI 路由、WS 连接管理与 Redis 转发须保留明确类型标注。
- 修改连接补发快照、WS 推送或 `VisStreamForwarder` 消费逻辑前，先在 [tests/test_evaluation_and_web.py](../tests/test_evaluation_and_web.py) 与 [tests/integration/test_ws_push_and_vis_stream.py](../tests/integration/test_ws_push_and_vis_stream.py) 编写离线单测。
- 逻辑段间留空行；禁止使用 `data`、`info`、`result`、`tmp` 等泛化局部变量名。

## 局部验证

```bash
uv run --no-sync ty check web
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_evaluation_and_web.py tests/integration/test_ws_push_and_vis_stream.py -v
```
