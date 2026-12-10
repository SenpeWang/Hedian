# 核心基础设施（`core`）

`core/` 提供各业务模块、规则引擎与 Web 服务共用的基础设施，包括配置与路径管理、跨进程 Redis 事件总线、推理流同步对齐、原子持久化、fMP4 视频编码与纯标准库几何工具。本目录不包含具体的计算机视觉、语音识别或规程判定逻辑。

## 目录

```text
core/
├── __init__.py          # PEP 562 延迟导出公开入口
├── base_module.py       # BaseModule：感知模块生命周期模板（initialize -> process_video -> save_results）
├── base_storage.py      # write_json_atomic 与 BaseStorage：原子 JSON 落盘基类
├── config_manager.py    # ConfigManager：读取根 config.yaml（缺失时降级程序兜底常量）
├── event_bus.py         # EventTopic 与 EventBus：基于 Redis Stream 的跨进程发布/订阅总线
├── geometry.py          # point_in_polygon：纯标准库射线法多边形判定（兼容序列与 ndarray）
├── inference_stream.py  # InferenceStream：推理进程侧只写端（进度、快照、事件、完成信号）
├── inference_sync.py    # InferenceSync：Web 侧对齐中间件（per-source global_sec 计算与排序推送）
├── logger.py            # setup_logger / add_root_file_handler / redirect_file_logger
├── path_manager.py      # PathConfig：模型与产物目录解析
├── redis_conn.py        # get_redis_client：按 host/port/db 复用的连接池
└── vis_encoder.py       # VisEncoder：ffmpeg fMP4 编码与 box 切分推流
```

## 入口与用法

`core/__init__.py` 采用按需延迟导出，直接导入子模块或从 `core` 导入均可，不会提前拉起 `redis` 或 `numpy` 等重依赖：

```python
from core import ConfigManager, PathConfig, point_in_polygon, write_json_atomic

config = ConfigManager()
paths = PathConfig.from_config(config.to_dict())
out_file = paths.get_result_path("run_001", "demo", "summary.json")
write_json_atomic(str(out_file), {"inside": point_in_polygon((5, 5), [(0, 0), (10, 0), (10, 10), (0, 10)])})
```

## 协作契约

- **Redis 键约定**（详见 [API.md](../API.md)）：
  - 事件总线：`module:events:<topic>`（由 `EventTopic` 定义全部主题常量）
  - 推理流：`inference:progress`、`inference:snapshot`、`inference:results:all`、`inference:source_done`
  - 视觉流：`inference:vis_stream:{front|pop}`
- **事件对齐模型**：感知模块通过 `BaseModule.push_display()` 写入带 `localSec` 的事件；`InferenceSync` 以未结束且属于 `expected_sources` 的最小进度作为 `global_sec` 排序下发。
- **原子落盘**：所有 JSON 结果写入均应通过 `write_json_atomic()` 或 `BaseStorage._save_json_atomic()` 完成（先写 `.tmp` 再 `os.replace`）。

## 验证

```bash
python3 -m unittest tests/test_core.py -v
```
