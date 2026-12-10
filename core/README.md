# 核心基础设施（`core`）

## 定位与职责边界

`core/` 为业务模块、规程引擎与 Web 服务提供底层公共基础设施，包括配置与路径解析、跨进程 Redis 事件总线、推理流同步对齐、原子文件持久化、fMP4 编码、日志系统与纯标准库几何工具。**禁止反向依赖** `modules/`、`rules/`、`evaluation/` 或 `web/`。

## 目录

```text
core/
├── __init__.py          # PEP 562 延迟导出公开入口
├── base_module.py       # BaseModule：感知模块生命周期模板与父进程异常退出守护
├── base_storage.py      # write_json_atomic 与 BaseStorage：原子 JSON 落盘基类
├── config_manager.py    # ConfigManager：加载根 config.yaml 并提供缺失兜底常量
├── event_bus.py         # EventTopic 与 EventBus：基于 Redis Stream 的发布/订阅总线
├── geometry.py          # point_in_polygon：纯标准库射线法多边形判定（兼容序列与 ndarray）
├── inference_stream.py  # InferenceStream：推理子进程只写端（进度、快照、事件、完成标记）
├── inference_sync.py    # InferenceSync：Web 侧对齐器（global_sec 计算与按序聚合下发）
├── logger.py            # setup_logger / add_root_file_handler / redirect_file_logger
├── path_manager.py      # PathConfig：数据、模型与运行期结果目录解析
├── redis_conn.py        # get_redis_client：按 host/port/db 复用的连接池
└── vis_encoder.py       # VisEncoder：ffmpeg fMP4 转封装与 box 边界切片推流
```

## 核心契约与用法

- **PEP 562 延迟导入**：轻量工具或离线单测从 `core` 导入纯逻辑能力时不会触发 `redis` 或 `numpy` 初始化：

```python
from core import ConfigManager, PathConfig, point_in_polygon, write_json_atomic

config = ConfigManager()
paths = PathConfig.from_config(config.to_dict())
out_file = paths.get_result_path("run_001", "demo", "summary.json")
write_json_atomic(str(out_file), {"inside": point_in_polygon((5, 5), [(0, 0), (10, 0), (10, 10), (0, 10)])})
```

- **Redis 与对齐模型**（完整协议见 [API.md](../API.md)）：
  - 事件总线：`module:events:<topic>`（由 `EventTopic` 定义全部常量）；
  - 推理流：`inference:progress`、`inference:snapshot`、`inference:results:all`、`inference:source_done`、`inference:vis_stream:{front|pop}`；
  - 仅未结束且属于 `expected_sources` 的最小进度参与 `global_sec` 推进，保证停用模块不卡住全链路。

## 生产运维与扩展约束

- **原子持久化红线**：任何模块输出 JSON 文件均须通过 `write_json_atomic()` 或 `BaseStorage._save_json_atomic()`（先写临时文件后 `os.replace`）落盘，禁止裸 `open(..., "w")` 直写结果文件导致读半包。
- **日志汇聚**：各子进程启动后通过 `redirect_file_logger()` 将日志统一写往 `{result_dir}/run.log`，便于单次运行故障溯源。
- **纯逻辑隔离**：修改 `core/geometry.py` 时严禁引入 `cv2`、`torch` 等重依赖。

## 本地验证

```bash
python3 -m unittest tests/test_core.py -v
```
