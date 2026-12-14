"""HTTP 服务器模块 (FastAPI).

负责 FastAPI 路由、WebSocket 入口与静态前端托管。
"""

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from interfaces.ws_handler import WSHandler

logger = logging.getLogger("interfaces.http_server")


def create_app(
    config: dict[str, Any],
    event_bus_middleware: Any,
    paths: Any,
    inference_sync_middleware: Any | None = None,
) -> FastAPI:
    """创建 FastAPI 应用.

    Args:
        config: 全局配置字典.
        event_bus_middleware: 跨进程消息总线中间件.
        paths: 路径配置.
        inference_sync_middleware: 推理流同步对齐中间件，可为 None.

    Returns:
        已装配全部路由与静态托管的 FastAPI 应用.
    """
    del paths
    app = FastAPI(title="Hedian A_DemoSrc")

    ws_handler = WSHandler()

    pipeline_state = {"status": "idle"}

    def _get_redis() -> Any:
        """新建 Redis 连接（连接参数从 config 注入）.

        Returns:
            已连接的 Redis 客户端实例.
        """
        from infra.redis_conn import get_redis_client

        return get_redis_client(
            host=config.get("redis_host", "localhost"),
            port=config.get("redis_port", 6379),
            db=config.get("redis_db", 0),
        )

    app.state.ws_handler = ws_handler
    app.state.pipeline_state = pipeline_state
    app.state.inference_sync_middleware = inference_sync_middleware
    ws_handler.set_state_refs(config.get("duration", 0.0), pipeline_state, inference_sync_middleware)

    @app.post("/start")
    async def start(request: Request) -> dict[str, Any]:
        """启动流水线（幂等：已在运行时拒绝重复启动）.

        Args:
            request: 当前 HTTP 请求对象, 用于记录启动来源主机.

        Returns:
            启动结果, status 为 started 或 already_running.
        """
        if pipeline_state["status"] == "running":
            logger.warning("拒绝重复启动：流水线已在运行")
            return {"status": "already_running"}

        redis_client = _get_redis()
        redis_client.flushdb()
        ws_handler.reset()
        logger.info("已执行 r.flushdb() 彻底清空 Redis 历史残留数据")

        sig_time = time.time()
        redis_client.set("pipeline:start_signal", str(sig_time), ex=3600)

        from datetime import datetime

        new_run_id = datetime.fromtimestamp(sig_time).strftime("%Y%m%d_%H%M%S")
        config["run_id"] = new_run_id

        if inference_sync_middleware:
            inference_sync_middleware.reset()

        event_bus_middleware.publish("pipeline.start", {"run_id": new_run_id}, timestamp=sig_time)

        pipeline_state["status"] = "running"
        client_host = request.client.host if request.client else "unknown"
        logger.info(f"启动信号已设置，run_id={new_run_id}，来源: {client_host}")
        return {"status": "started"}

    @app.post("/stop")
    async def stop(request: Request) -> dict[str, Any]:
        """停止流水线并清理 Redis 中残留的推理/模块/流水线状态.

        Args:
            request: 当前 HTTP 请求对象.

        Returns:
            停止结果, 含 status 与被终止的推理子进程数.
        """
        del request
        stop_fn = getattr(app.state, "stop_pipeline", None)
        stopped_count = 0
        if stop_fn:
            stopped_count = stop_fn()

        redis_client = _get_redis()
        for key in redis_client.scan_iter("inference:*"):
            redis_client.delete(key)
        for key in redis_client.scan_iter("module:*"):
            redis_client.delete(key)
        for key in redis_client.scan_iter("pipeline:*"):
            redis_client.delete(key)

        if inference_sync_middleware:
            inference_sync_middleware.reset()

        pipeline_state["status"] = "idle"
        ws_handler.push(
            {
                "source": "done",
                "tag": "stop",
                "data": {"reason": "user_stopped"},
            }
        )
        logger.info(f"收到主动停止请求，已终止 {stopped_count} 个运行中的推理子进程，显存与状态切回 idle")
        return {"status": "stopped", "terminated_processes": stopped_count}

    @app.post("/reset")
    async def reset(request: Request) -> dict[str, Any]:
        """页面刷新时调用:kill 推理子进程 + 清空 Redis 状态 + 清 init 缓存.

        Args:
            request: 当前 HTTP 请求对象.

        Returns:
            重置结果, 含 status 与被终止的推理子进程数.
        """
        del request
        stop_fn = getattr(app.state, "stop_pipeline", None)
        stopped_count = stop_fn() if stop_fn else 0
        redis_client = _get_redis()
        redis_client.flushdb()
        if inference_sync_middleware:
            inference_sync_middleware.reset()
        ws_handler.clear_vis_cache()
        pipeline_state["status"] = "idle"
        logger.info(f"页面刷新重置:已终止 {stopped_count} 个推理子进程,清空状态,切回 idle")
        return {"status": "reset", "terminated_processes": stopped_count}

    @app.websocket("/ws/data")
    async def websocket_data(websocket: WebSocket) -> None:
        """处理 WebSocket 双工连接:接收心跳与播放进度,断开时注销连接.

        Args:
            websocket: 客户端 WebSocket 连接.
        """
        ws_handler.set_event_loop(asyncio.get_running_loop())
        await ws_handler.connect(websocket)
        try:
            while True:
                client_text = await websocket.receive_text()
                try:
                    client_msg = json.loads(client_text)
                    if isinstance(client_msg, dict) and client_msg.get("type") == "playback_progress":
                        current_sec = client_msg.get("current_sec", 0.0)
                        ws_handler.update_playback_sec(current_sec)
                except Exception as parse_error:
                    logger.debug(f"忽略无效 WebSocket 客户端消息: {parse_error}")
        except WebSocketDisconnect:
            ws_handler.disconnect(websocket)
        except Exception as error:
            logger.debug(f"WebSocket 非预期断开: {error}")
            ws_handler.disconnect(websocket)

    async def _video_response(prefix: str, name: str) -> Response:
        """流式提供视角视频文件（支持 HTTP Range 206 硬解与原生声音）.

        Args:
            prefix: 视角前缀, 用于错误提示, front 或 pop.
            name: 视频文件名（不含扩展名）.

        Returns:
            命中的视频文件响应; 未找到时返回 404 JSON 响应.
        """
        base_dir = Path(__file__).resolve().parent.parent
        for ext in ("mp4", "mpg"):
            candidate = base_dir / "data/videos" / f"{name}.{ext}"
            if candidate.is_file():
                return FileResponse(str(candidate), media_type="video/mp4")
        return JSONResponse({"error": f"{prefix} video not found"}, status_code=404)

    @app.get("/api/video/front")
    async def get_video_front() -> Response:
        """流式提供前置视角视频流.

        Returns:
            前置视角视频文件响应; 未找到时返回 404 JSON 响应.
        """
        return await _video_response("front", "camFRONT")

    @app.get("/api/video/pop")
    async def get_video_pop() -> Response:
        """流式提供俯视视角视频流.

        Returns:
            俯视视角视频文件响应; 未找到时返回 404 JSON 响应.
        """
        return await _video_response("pop", "camPOP")

    @app.get("/status")
    async def status() -> dict[str, Any]:
        """获取流水线状态与在线 WebSocket 客户端数.

        Returns:
            含 pipeline 状态与 ws_clients 在线数的字典.
        """
        return {
            "pipeline": pipeline_state["status"],
            "ws_clients": ws_handler.get_client_count(),
        }

    @app.get("/api/config")
    async def get_config() -> dict[str, Any]:
        """获取运行时配置.

        Returns:
            当前运行时配置字典.
        """
        return config

    @app.get("/api/modules")
    async def get_modules() -> dict[str, Any]:
        """获取启用的模块配置.

        Returns:
            含 modules 字段的模块配置字典.
        """
        return {"modules": config.get("modules", {})}

    class NoCacheStaticFiles(StaticFiles):
        """禁用浏览器缓存的静态文件服务."""

        async def get_response(self, path: str, scope: Any) -> Response:
            """生成带禁用缓存响应头的静态文件响应.

            Args:
                path: 请求的静态文件路径.
                scope: ASGI 连接作用域.

            Returns:
                已附加 Cache-Control/Pragma/Expires 响应头的文件响应.
            """
            response = await super().get_response(path, scope)
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
            return response

    dist_dir = Path(__file__).parent.parent / "frontend" / "dist"
    if dist_dir.is_dir():
        app.mount(
            "/",
            NoCacheStaticFiles(directory=str(dist_dir), html=True),
            name="static",
        )

    return app
