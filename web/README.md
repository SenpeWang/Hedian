# Web 服务层（`web`）

`web/` 基于 FastAPI 提供管线控制 HTTP 接口、WebSocket 双工数据通道、静态前端托管及视觉流转发服务。本目录不包含感知推理或规程判定逻辑，所有业务状态通过 `EventBus`、`InferenceSync` 与 Redis 交换。

## 目录

```text
web/
├── __init__.py       # 导出 create_app 与 WSHandler
├── http_server.py    # create_app：FastAPI 路由装配与无缓存静态资源托管（frontend/dist）
├── ws_handler.py     # WSHandler：WebSocket 连接管理、状态快照补发、文本/二进制帧下发与播放进度接收
└── vis_forwarder.py  # VisStreamForwarder：后台消费 Redis fMP4 视觉流并转发至 WSHandler
```

## 主要接口

- **控制与状态路由**：`POST /start`、`POST /stop`、`POST /reset`、`GET /status`、`GET /api/config`、`GET /api/modules`
- **媒体与实时通道**：`GET /api/video/front`、`GET /api/video/pop`、`WS /ws/data`
- **视觉流转发**：`VisStreamForwarder` 后台双线程持续读取 Redis `inference:vis_stream:{front|pop}` 的 `init`/`media`/`end` 段，并按二进制协议经 `WSHandler.send_vis_chunk()` 推送前端 MSE 缓冲。

完整请求/响应字段与 WebSocket 消息协议见 [API.md](../API.md)；对应前端客户端实现见 [frontend/README.md](../frontend/README.md)。

## 用法与检查

Web 服务由根目录 [main.py](../main.py) 的 `run_web_process()` 拉起，监听端口由 [config.yaml](../config.yaml) 的 `app.port` 控制：

```bash
python3 -m compileall -q web
```
