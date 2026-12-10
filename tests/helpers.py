"""测试辅助工具（轻量桩与内存替身）."""

from __future__ import annotations

import sys
import types
from collections import defaultdict
from typing import Any, Callable, Dict, List, Tuple


def ensure_redis_stub() -> None:
    """在未安装 redis 包的轻量环境下注入最小桩模块.

    仅当环境无法导入真实 redis 时生效, 以支持导入 EventBus 与 EventTopic.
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
    redis_mod.exceptions = exceptions_mod
    redis_mod.ConnectionPool = ConnectionPool
    redis_mod.Redis = Redis
    sys.modules["redis"] = redis_mod
    sys.modules["redis.exceptions"] = exceptions_mod


class FakeEventBus:
    """内存版事件总线替身, 接口与 EventBus.subscribe / publish 兼容."""

    def __init__(self) -> None:
        """初始化订阅表与历史发布列表."""
        self.subscribers: Dict[str, List[Callable[[Dict[str, Any]], None]]] = defaultdict(list)
        self.published: List[Dict[str, Any]] = []

    def subscribe(
        self, msg_type: str, callback: Callable[[Dict[str, Any]], None]
    ) -> None:
        """注册事件回调.

        Args:
            msg_type: 事件主题.
            callback: 回调函数.
        """
        self.subscribers[msg_type].append(callback)

    def publish(
        self,
        msg_type: str,
        data: Dict[str, Any],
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

    def __init__(self, store: "FakeRedis") -> None:
        self._store = store
        self._ops: List[Tuple[str, str, str]] = []

    def hset(self, key: str, field: str, value: str) -> "_FakePipeline":
        """缓冲一条 HSET 操作."""
        self._ops.append((key, field, value))
        return self

    def execute(self) -> List[int]:
        """批量提交所有缓冲的 HSET 操作."""
        return [
            self._store.hset(key, field, value)
            for key, field, value in self._ops
        ]


class FakeRedis:
    """最小内存 Redis 替身, 供 InferenceStream 单测使用."""

    def __init__(self) -> None:
        """初始化哈希表与流存储."""
        self.hashes: Dict[str, Dict[str, str]] = defaultdict(dict)
        self.streams: Dict[str, List[Tuple[str, Dict[str, str]]]] = defaultdict(list)
        self._seq = 0

    def ping(self) -> bool:
        """返回连通状态."""
        return True

    def hset(self, key: str, field: str, value: str) -> int:
        """写入哈希字段."""
        is_new = 0 if field in self.hashes[key] else 1
        self.hashes[key][field] = str(value)
        return is_new

    def hgetall(self, key: str) -> Dict[str, str]:
        """读取哈希全部字段."""
        return dict(self.hashes.get(key, {}))

    def hdel(self, key: str, *fields: str) -> int:
        """删除哈希字段."""
        removed = 0
        bucket = self.hashes.get(key, {})
        for field in fields:
            if field in bucket:
                del bucket[field]
                removed += 1
        return removed

    def xadd(self, key: str, fields: Dict[str, str]) -> str:
        """向流追加一条消息."""
        self._seq += 1
        entry_id = f"{self._seq}-0"
        self.streams[key].append((entry_id, dict(fields)))
        return entry_id

    def xlen(self, key: str) -> int:
        """返回流长度."""
        return len(self.streams.get(key, []))

    def delete(self, *keys: str) -> int:
        """删除指定键."""
        removed = 0
        for key in keys:
            if key in self.hashes:
                del self.hashes[key]
                removed += 1
            if key in self.streams:
                del self.streams[key]
                removed += 1
        return removed

    def pipeline(self) -> _FakePipeline:
        """创建批处理管道."""
        return _FakePipeline(self)
