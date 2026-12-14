# 运行时中间件层（`runtime`）

## 定位与职责边界

`runtime/` 承担跨进程数据面中间件职责（不含 ASGI HTTP Middleware），包括跨进程 Redis 事件总线、推理流写入端、多源推理时钟对齐与 fMP4 视觉流编码推流。本层仅可向下依赖 [infra](../infra/README.md)，**禁止反向依赖** `perception/`、`rules/`、`evaluation/`、`interfaces/` 或 `orchestrator/`，且禁止引入 CV/GPU 重依赖。

## 目录

```text
runtime/
├── __init__.py          # PEP 562 延迟导出全部 *Middleware 类与 EventTopic
├── event_bus.py         # EventTopic 与 EventBusMiddleware：基于 Redis Stream 的发布/订阅事件总线中间件
├── inference_stream.py  # InferenceStreamMiddleware：推理子进程只写端中间件（进度、快照、事件、完成标记）
├── inference_sync.py    # InferenceSyncMiddleware：Web 侧多源时间轴对齐与按序聚合推送中间件
└── vis_encoder.py       # VisEncoderMiddleware：ffmpeg fMP4 转封装与按 MP4 box 边界切片推流中间件
```

## 核心契约与时间轴隔离

- **权威中间件命名**：全链路统一使用 `*Middleware` 后缀类与 `*_middleware` 实例/参数名：
  - `EventBusMiddleware` / `event_bus_middleware`
  - `InferenceStreamMiddleware` / `inference_stream_middleware`
  - `InferenceSyncMiddleware` / `inference_sync_middleware`
  - `VisEncoderMiddleware` / `vis_encoder_middleware`
- **Redis 与协议契约**（完整定义见 [API.md](../API.md)）：
  - 事件总线：`module:events:<topic>`（由 `EventTopic` 定义全部常量）；
  - 推理流：`inference:progress`、`inference:snapshot`、`inference:results:all`、`inference:source_done`、`inference:vis_stream:{front|pop}`；
  - 仅未结束且属于 `expected_sources` 的最小进度参与 `global_sec` 推进，保证停用模块不阻塞全链路。
- **三条时间轴严格隔离**：`local_sec`（源视频秒数）、`global_sec`（推理全局对齐时钟）与 `now`（墙钟仅用于超时/节流）严禁混用。

## 本地验证

```bash
uv run --no-sync python -m unittest tests/test_runtime_middleware.py -v
```
