# 接口层（`interfaces`）

## 定位与职责边界

`interfaces/` 基于 FastAPI 承接 HTTP 控制与查询路由、`/ws/data` WebSocket 双工通信、Redis 视觉流转发以及静态前端托管。本目录**不执行感知推理、视频编解码或规程状态机判定**，仅通过注入的 `EventBusMiddleware`、`InferenceSyncMiddleware` 与 Redis 客户端交换运行态，且严禁引入重推理依赖。

## 目录

```text
interfaces/
├── __init__.py       # 导出 create_app、WSHandler 与 VisStreamForwarder
├── http_server.py    # create_app：装配 HTTP / WS 路由与 NoCacheStaticFiles 静态托管
├── ws_handler.py     # WSHandler：连接池管理、快照补发、文本/二进制下发与播放进度接收
└── vis_forwarder.py  # VisStreamForwarder：后台双线程消费 Redis fMP4 流并转发至 WSHandler
```

## 核心接口与行为契约

- **控制与查询路由**：`POST /start`（幂等，启动前 `flushdb`）、`POST /stop`（仅按前缀清理推理/模块/流水线键并发 WS `done`）、`POST /reset`（`flushdb` + 清可视化 init 缓存，不发 WS `done`）、`GET /status`、`GET /api/config`、`GET /api/modules`。
- **媒体与双工通道**：`GET /api/video/front` / `GET /api/video/pop`（Range 206 流式下发 `data/videos/cam<FRONT|POP>.{mp4,mpg}`）、`WS /ws/data`。
- **视觉流转发**：`VisStreamForwarder` 消费 `inference:vis_stream:{front|pop}` 的 `init` / `media` / `end` 分片，由 `WSHandler.send_vis_chunk()` 封装为带 2 字节头部（`channel + type`）的二进制帧推给前端 MSE。

完整字段定义、错误码与时序协议见 [API.md](../API.md)。

## 生产运维与安全注意事项

- **静态托管前提**：`/` 通过 `NoCacheStaticFiles` 挂载 `frontend/dist/`（禁用浏览器缓存）；部署或发版前必须先执行前端 `npm run build`。
- **安全边界**：本服务未内置认证、CORS 与 TLS；生产部署须通过内网隔离或前置反向代理落实 HTTPS / WSS、访问认证与 WebSocket 长连接超时放行（参见根 [README.md](../README.md#生产部署与安全基线)）。
- **多实例 Redis**：因 `/start` 与 `/reset` 执行 `flushdb()`，多实例部署须为每个服务进程指定独立 `--port` 与 `--redis-db`。

## 本地验证

```bash
uv run --no-sync python -m unittest tests/test_evaluation_and_interfaces.py -v
```
