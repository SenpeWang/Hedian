"""测试辅助工具（轻量桩与内存替身）."""

from __future__ import annotations

import asyncio
import sys
import threading
import time
import types
from collections import defaultdict
from collections.abc import Callable
from typing import Any


def ensure_redis_stub() -> None:
    """在未安装 redis 包的轻量环境下注入最小桩模块.

    仅当环境无法导入真实 redis 时生效, 以支持导入 EventBusMiddleware 与 EventTopic.
    """
    if "redis" in sys.modules:
        return
    try:
        __import__("redis")
        return
    except ImportError:
        pass

    redis_mod = types.ModuleType("redis")
    exceptions_mod = types.ModuleType("redis.exceptions")

    class ResponseError(Exception):
        """Redis 响应异常桩."""

    class ConnectionPool:
        """Redis 连接池桩."""

        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

    class Redis:
        """Redis 客户端桩."""

        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

    exceptions_mod.ResponseError = ResponseError
    exceptions_mod.ConnectionError = ConnectionError
    redis_mod.exceptions = exceptions_mod
    redis_mod.RedisError = Exception
    redis_mod.ConnectionError = ConnectionError
    redis_mod.ConnectionPool = ConnectionPool
    redis_mod.Redis = Redis
    sys.modules["redis"] = redis_mod
    sys.modules["redis.exceptions"] = exceptions_mod


def ensure_fastapi_stub() -> None:
    """在未安装 fastapi 包的轻量环境下注入最小桩模块.

    仅当环境无法导入真实 fastapi 时生效, 以支持导入 interfaces 包.
    """
    if "fastapi" in sys.modules:
        return
    try:
        __import__("fastapi")
        return
    except ImportError:
        pass

    fastapi_mod = types.ModuleType("fastapi")
    responses_mod = types.ModuleType("fastapi.responses")
    staticfiles_mod = types.ModuleType("fastapi.staticfiles")

    class _StubType:
        """FastAPI 占位基类."""

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            del args, kwargs

    class WebSocket(_StubType):
        """FastAPI WebSocket 类型占位桩."""

    class FastAPI(_StubType):
        """FastAPI 应用类型占位桩."""

    class Request(_StubType):
        """FastAPI Request 类型占位桩."""

    class WebSocketDisconnect(Exception):
        """FastAPI WebSocket 断连异常占位桩."""

    class StaticFiles(_StubType):
        """FastAPI StaticFiles 占位桩."""

    fastapi_mod.FastAPI = FastAPI
    fastapi_mod.Request = Request
    fastapi_mod.WebSocket = WebSocket
    fastapi_mod.WebSocketDisconnect = WebSocketDisconnect
    responses_mod.FileResponse = _StubType
    responses_mod.JSONResponse = _StubType
    responses_mod.Response = _StubType
    staticfiles_mod.StaticFiles = StaticFiles
    fastapi_mod.responses = responses_mod
    fastapi_mod.staticfiles = staticfiles_mod
    sys.modules["fastapi"] = fastapi_mod
    sys.modules["fastapi.responses"] = responses_mod
    sys.modules["fastapi.staticfiles"] = staticfiles_mod


class FakeWebSocket:
    """内存版 WebSocket 连接替身, 记录推送的文本帧与二进制帧."""

    def __init__(self) -> None:
        """初始化接收缓冲区与同步条件变量."""
        self.accepted: bool = False
        self.sent_texts: list[str] = []
        self.sent_bytes: list[bytes] = []
        self._cond = threading.Condition()

    async def accept(self) -> None:
        """模拟接受 WebSocket 握手."""
        self.accepted = True

    async def send_text(self, text: str) -> None:
        """记录推送的文本帧并唤醒等待方."""
        with self._cond:
            self.sent_texts.append(text)
            self._cond.notify_all()

    async def send_bytes(self, data: bytes) -> None:
        """记录推送的二进制帧并唤醒等待方."""
        with self._cond:
            self.sent_bytes.append(bytes(data))
            self._cond.notify_all()

    def wait_for(self, predicate: Callable[[], bool], timeout: float = 3.0) -> bool:
        """等待推送缓冲满足给定条件.

        Args:
            predicate: 状态检查函数.
            timeout: 最大等待秒数.

        Returns:
            条件在超时前满足返回 True, 否则返回 False.
        """
        deadline = time.monotonic() + timeout
        with self._cond:
            while not predicate():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._cond.wait(timeout=remaining)
            return True


class AsyncLoopRunner:
    """在独立后台线程运行 asyncio 事件循环的测试上下文管理器."""

    def __init__(self) -> None:
        """初始化后台事件循环状态."""
        self.loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="test_asyncio_loop")
        self._closed = False

    def _run_loop(self) -> None:
        """启动并在后台线程保持事件循环运行."""
        asyncio.set_event_loop(self.loop)
        self.loop.call_soon(self._ready.set)
        self.loop.run_forever()

    def __enter__(self) -> AsyncLoopRunner:
        """启动后台事件循环线程并等待就绪."""
        self._thread.start()
        self._ready.wait(timeout=3.0)
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        """停止并关闭后台事件循环."""
        self.close()

    def run(self, coro: Any, timeout: float = 5.0) -> Any:
        """在后台事件循环线程执行协程并等待结果.

        Args:
            coro: 待执行协程对象.
            timeout: 等待超时秒数.

        Returns:
            协程返回值.
        """
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return future.result(timeout=timeout)

    def close(self) -> None:
        """安全停止并清理后台事件循环."""
        if self._closed:
            return
        self._closed = True
        if self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
        if self._thread.is_alive():
            self._thread.join(timeout=3.0)
        if not self.loop.is_closed():
            self.loop.close()


class FakeEventBus:
    """内存版事件总线替身, 接口与 EventBusMiddleware.subscribe / publish 兼容."""

    def __init__(self) -> None:
        """初始化订阅表与历史发布列表."""
        self.subscribers: dict[str, list[Callable[[dict[str, Any]], None]]] = defaultdict(list)
        self.published: list[dict[str, Any]] = []

    def subscribe(self, msg_type: str, callback: Callable[[dict[str, Any]], None]) -> None:
        """注册事件回调.

        Args:
            msg_type: 事件主题.
            callback: 回调函数.
        """
        self.subscribers[msg_type].append(callback)

    def publish(
        self,
        msg_type: str,
        data: dict[str, Any],
        timestamp: float = 0.0,
    ) -> None:
        """同步分发事件并记录历史.

        Args:
            msg_type: 事件主题.
            data: 业务载荷.
            timestamp: 视频时间轴秒数.
        """
        event = {"type": msg_type, "data": data, "ts": timestamp}
        self.published.append(event)
        for callback in list(self.subscribers.get(msg_type, [])):
            callback(event)


class _FakePipeline:
    """FakeRedis 事务管道."""

    def __init__(self, store: FakeRedis) -> None:
        self._store = store
        self._ops: list[tuple[str, tuple[Any, ...]]] = []

    def hset(self, key: str, field: str, value: str) -> _FakePipeline:
        """缓冲一条 HSET 操作."""
        self._ops.append(("hset", (key, field, value)))
        return self

    def xdel(self, key: str, *entry_ids: str) -> _FakePipeline:
        """缓冲一条 XDEL 操作."""
        self._ops.append(("xdel", (key, *entry_ids)))
        return self

    def execute(self) -> list[int]:
        """批量提交所有缓冲的管道操作."""
        results: list[int] = []
        for op_name, op_args in self._ops:
            if op_name == "hset":
                results.append(self._store.hset(*op_args))
            elif op_name == "xdel":
                results.append(self._store.xdel(*op_args))
        return results


class FakeRedis:
    """最小内存 Redis 替身, 兼容 InferenceStreamMiddleware / EventBusMiddleware / VisStreamForwarder."""

    def __init__(self, decode_responses: bool = True) -> None:
        """初始化哈希表、流存储与消费组游标."""
        self._decode_responses = decode_responses
        self.connection_pool = types.SimpleNamespace(connection_kwargs={"db": 0})
        self.hashes: dict[str, dict[str, str]] = defaultdict(dict)
        self.streams: dict[str, list[tuple[str, dict[Any, Any]]]] = defaultdict(list)
        self.strings: dict[str, str] = {}
        self.flushed_count: int = 0
        self.closed: bool = False
        self._seq = 0
        self._cond = threading.Condition()
        self._groups: dict[tuple[str, str], int] = {}
        self._acked: dict[tuple[str, str], list[str]] = defaultdict(list)

    @staticmethod
    def _norm_key(key: Any) -> str:
        """统一键名为 str 以便内部字典索引."""
        return key.decode() if isinstance(key, bytes) else str(key)

    @staticmethod
    def _entry_seq(entry_id: Any) -> int:
        """解析 Stream 条目 ID 的单调递增序号."""
        raw = entry_id.decode() if isinstance(entry_id, bytes) else str(entry_id)
        return int(raw.split("-", 1)[0])

    def _format_entry(self, entry_id: str, fields: dict[Any, Any]) -> tuple[Any, dict[Any, Any]]:
        """按 decode_responses 设置格式化单条 Stream 返回项."""
        if self._decode_responses:
            return entry_id, dict(fields)
        encoded_fields = {(k.encode() if isinstance(k, str) else k): v for k, v in fields.items()}
        return entry_id.encode(), encoded_fields

    def ping(self) -> bool:
        """返回连通状态."""
        return True

    def hset(self, key: str, field: str, value: str) -> int:
        """写入哈希字段."""
        k = self._norm_key(key)
        with self._cond:
            is_new = 0 if field in self.hashes[k] else 1
            self.hashes[k][field] = str(value)
            return is_new

    def hgetall(self, key: str) -> dict[str, str]:
        """读取哈希全部字段."""
        k = self._norm_key(key)
        with self._cond:
            return dict(self.hashes.get(k, {}))

    def hdel(self, key: str, *fields: str) -> int:
        """删除哈希字段."""
        k = self._norm_key(key)
        with self._cond:
            removed = 0
            bucket = self.hashes.get(k, {})
            for field in fields:
                if field in bucket:
                    del bucket[field]
                    removed += 1
            return removed

    def xadd(
        self,
        key: str,
        fields: dict[Any, Any],
        maxlen: int | None = None,
        approximate: bool = True,
    ) -> Any:
        """向流追加一条消息并唤醒阻塞读取方."""
        k = self._norm_key(key)
        stored_fields = (
            dict(fields)
            if self._decode_responses
            else {(fk.encode() if isinstance(fk, str) else fk): fv for fk, fv in fields.items()}
        )
        with self._cond:
            self._seq += 1
            entry_id = f"{self._seq}-0"
            self.streams[k].append((entry_id, stored_fields))
            if maxlen is not None and maxlen > 0 and len(self.streams[k]) > maxlen:
                self.streams[k] = self.streams[k][-maxlen:]
            self._cond.notify_all()
            return entry_id if self._decode_responses else entry_id.encode()

    def xlen(self, key: str) -> int:
        """返回流长度."""
        k = self._norm_key(key)
        with self._cond:
            return len(self.streams.get(k, []))

    def xrange(
        self,
        key: str,
        min: str = "-",
        max: str = "+",
        count: int | None = None,
    ) -> list[tuple[Any, dict[Any, Any]]]:
        """按 ID 区间读取流条目."""
        k = self._norm_key(key)
        with self._cond:
            entries = list(self.streams.get(k, []))
        if min != "-":
            min_seq = self._entry_seq(min)
            entries = [(eid, fields) for eid, fields in entries if self._entry_seq(eid) >= min_seq]
        if max != "+":
            max_seq = self._entry_seq(max)
            entries = [(eid, fields) for eid, fields in entries if self._entry_seq(eid) <= max_seq]
        if count is not None:
            entries = entries[:count]
        return [self._format_entry(eid, fields) for eid, fields in entries]

    def xread(
        self,
        streams: dict[Any, Any],
        count: int | None = None,
        block: int | None = None,
    ) -> list[tuple[Any, list[tuple[Any, dict[Any, Any]]]]]:
        """按末尾游标增量读取一个或多个 Stream."""

        def _collect() -> list[tuple[Any, list[tuple[Any, dict[Any, Any]]]]]:
            collected: list[tuple[Any, list[tuple[Any, dict[Any, Any]]]]] = []
            for raw_key, raw_last in streams.items():
                k = self._norm_key(raw_key)
                last_seq = self._entry_seq(raw_last)
                matched = [
                    self._format_entry(eid, fields)
                    for eid, fields in self.streams.get(k, [])
                    if self._entry_seq(eid) > last_seq
                ]
                if count is not None:
                    matched = matched[:count]
                if matched:
                    ret_key = k if self._decode_responses else k.encode()
                    collected.append((ret_key, matched))
            return collected

        with self._cond:
            out = _collect()
            if not out and block is not None and block > 0:
                self._cond.wait(timeout=min(block / 1000.0, 0.05))
                out = _collect()
            return out

    def xgroup_create(
        self,
        key: str,
        group: str,
        id: str = "0",
        mkstream: bool = False,
    ) -> None:
        """创建消费者组, 已存在时按 Redis 协议抛出 ResponseError(BUSYGROUP)."""
        import redis

        k = self._norm_key(key)
        with self._cond:
            if (k, group) in self._groups:
                raise redis.exceptions.ResponseError("BUSYGROUP Consumer Group name already exists")
            if mkstream and k not in self.streams:
                self.streams[k] = []
            if id == "$":
                entries = self.streams.get(k, [])
                cursor = self._entry_seq(entries[-1][0]) if entries else 0
            else:
                cursor = 0 if id in ("0", "0-0") else self._entry_seq(id)
            self._groups[(k, group)] = cursor

    def xreadgroup(
        self,
        group: str,
        consumer: str,
        streams: dict[Any, Any],
        count: int | None = None,
        block: int | None = None,
    ) -> list[tuple[Any, list[tuple[Any, dict[Any, Any]]]]]:
        """从消费者组读取未消费条目并推进组游标."""
        del consumer

        def _collect() -> list[tuple[Any, list[tuple[Any, dict[Any, Any]]]]]:
            collected: list[tuple[Any, list[tuple[Any, dict[Any, Any]]]]] = []
            for raw_key, raw_id in streams.items():
                k = self._norm_key(raw_key)
                if (k, group) not in self._groups:
                    continue
                cursor = self._groups[(k, group)]
                if str(raw_id) != ">":
                    continue
                matched_raw = [
                    (eid, fields) for eid, fields in self.streams.get(k, []) if self._entry_seq(eid) > cursor
                ]
                if count is not None:
                    matched_raw = matched_raw[:count]
                if matched_raw:
                    self._groups[(k, group)] = self._entry_seq(matched_raw[-1][0])
                    formatted = [self._format_entry(eid, fields) for eid, fields in matched_raw]
                    ret_key = k if self._decode_responses else k.encode()
                    collected.append((ret_key, formatted))
            return collected

        with self._cond:
            out = _collect()
            if not out and block is not None and block > 0:
                self._cond.wait(timeout=min(block / 1000.0, 0.05))
                out = _collect()
            return out

    def xack(self, key: str, group: str, *entry_ids: str) -> int:
        """记录消费组确认的消息 ID."""
        k = self._norm_key(key)
        with self._cond:
            self._acked[(k, group)].extend(eid.decode() if isinstance(eid, bytes) else str(eid) for eid in entry_ids)
            return len(entry_ids)

    def xdel(self, key: str, *entry_ids: str) -> int:
        """删除流中指定条目 ID."""
        k = self._norm_key(key)
        id_set = {eid.decode() if isinstance(eid, bytes) else str(eid) for eid in entry_ids}
        with self._cond:
            if k not in self.streams or not id_set:
                return 0
            before = len(self.streams[k])
            self.streams[k] = [(eid, fields) for eid, fields in self.streams[k] if eid not in id_set]
            return before - len(self.streams[k])

    def xtrim(self, key: str, maxlen: int, approximate: bool = True) -> int:
        """裁剪流长度至最近 maxlen 条."""
        del approximate
        k = self._norm_key(key)
        with self._cond:
            if k not in self.streams or len(self.streams[k]) <= maxlen:
                return 0
            removed = len(self.streams[k]) - maxlen
            self.streams[k] = self.streams[k][-maxlen:]
            return removed

    def set(self, key: str, value: str, ex: int | None = None) -> bool:
        """写入字符串键值."""
        del ex
        norm_key = self._norm_key(key)
        with self._cond:
            self.strings[norm_key] = str(value)
            return True

    def scan_iter(self, pattern: str) -> list[str]:
        """按前缀或通配符模式扫描全部已有键."""
        import fnmatch

        with self._cond:
            all_keys = set(self.hashes.keys()) | set(self.streams.keys()) | set(self.strings.keys())
            return sorted(key for key in all_keys if fnmatch.fnmatch(key, pattern))

    def flushdb(self) -> bool:
        """清空内存 Redis 全部键并计数."""
        with self._cond:
            self.hashes.clear()
            self.streams.clear()
            self.strings.clear()
            self._groups.clear()
            self._acked.clear()
            self.flushed_count += 1
            return True

    def close(self) -> None:
        """标记连接已关闭."""
        self.closed = True

    def delete(self, *keys: str) -> int:
        """删除指定键."""
        with self._cond:
            removed = 0
            for raw_key in keys:
                k = self._norm_key(raw_key)
                if k in self.hashes:
                    del self.hashes[k]
                    removed += 1
                if k in self.streams:
                    del self.streams[k]
                    removed += 1
                if k in self.strings:
                    del self.strings[k]
                    removed += 1
            return removed

    def pipeline(self) -> _FakePipeline:
        """创建批处理管道."""
        return _FakePipeline(self)
