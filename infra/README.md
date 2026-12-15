# 基础设施层（`infra`）

## 定位与职责边界

`infra/` 为全仓所有上层提供无重依赖的公共底座能力，包括全局配置加载、路径解析、机室工位与 ROI 场景加载、Redis 连接池复用、原子 JSON 持久化、统一日志与纯标准库几何工具。**禁止反向依赖** `runtime/`、`perception/`、`rules/`、`evaluation/`、`interfaces/` 或 `orchestrator/`，亦禁止引入任何重推理库。

## 目录

```text
infra/
├── __init__.py          # PEP 562 延迟导出公开入口
├── base_storage.py      # write_json_atomic 与 BaseStorage：原子 JSON 落盘基类
├── config_manager.py    # ConfigManager：加载根 config.yaml 并提供缺失兜底常量
├── geometry.py          # Point / Polygon / point_in_polygon：纯标准库射线法多边形判定
├── logger.py            # setup_logger / add_root_file_handler / redirect_file_logger
├── path_manager.py      # PathConfig：数据、模型与运行期结果目录解析
├── redis_conn.py        # get_redis_client：按 host/port/db 复用的连接池
└── scene_config.py      # IDENTITIES / SceneConfig / load_scene：双机室工位与 ROI 加载
```

## 核心契约与用法

- **PEP 562 延迟导入**：轻量工具或离线单测从 `infra` 导入纯逻辑能力时不会提前初始化连接池：

```python
from infra import ConfigManager, PathConfig, point_in_polygon, write_json_atomic

config = ConfigManager()
paths = PathConfig.from_config(config.to_dict())
out_file = paths.get_result_path("run_001", "demo", "summary.json")
write_json_atomic(str(out_file), {"inside": point_in_polygon((5, 5), [(0, 0), (10, 0), (10, 10), (0, 10)])})
```

- **原子持久化红线**：任何模块输出 JSON 文件均须通过 `write_json_atomic()` 或 `BaseStorage._save_json_atomic()`（先写 `.tmp` 后 `os.replace`）落盘，禁止裸 `open(..., "w")` 直写结果文件导致读半包。
- **日志去重约束**：`add_root_file_handler()` 按规范化绝对路径去重已挂载的 `FileHandler`，防止同进程多入口初始化导致同一日志文件重复写入。
- **场景提升解耦**：`scene_config.py` 从原跟踪器提升至底座层，供多模态感知层各子包共享，消除横向依赖。

## 本地验证

```bash
uv run --no-sync python -m unittest tests/test_infra.py -v
```
