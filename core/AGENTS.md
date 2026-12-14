# 基础设施层协作指南（`core`）

全局铁律与编码规范见 [AGENTS.md](../AGENTS.md)；接口详情见 [README.md](README.md)。

## 域内硬约束

- **依赖边界**：[.importlinter](../.importlinter) 禁止 `core` 导入 `modules`、`rules`、`evaluation`、`web` 及任何重依赖；`core/geometry.py` 保持纯标准库实现；`core/__init__.py` 保持 PEP 562 `__getattr__` 延迟导出。
- **三条时间轴隔离**：严禁混用 `local_sec`（源视频时间）、`global_sec`（未结束 `expected_sources` 最小值）与 `now`（墙钟仅用于节流/超时）。
- **原子落盘与契约**：JSON 产物统一经 `write_json_atomic()` / `BaseStorage._save_json_atomic()` 落盘；`EventTopic`、Redis 键与冻结协议字典键（见 [API.md](../API.md)）禁止改名。
- **类型与 TDD**：全目录受 `ty check` 校验；改同步对齐、总线或落盘逻辑前先在 [tests/test_core.py](../tests/test_core.py) 补 `FakeRedis` 离线单测（冻结协议字典键除外，局部具名变量遵循 [命名规范.md](../命名规范.md)）。

## 局部验证

```bash
uv run --no-sync ty check core
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_core.py -v
```
