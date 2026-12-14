# 基础设施层协作指南（`core`）

全局铁律、PR 审查与编码总则见 [根 AGENTS.md](../AGENTS.md)；模块文件清单与接口用法见 [README.md](README.md)。

## 本层边界与依赖契约

- **禁止向上依赖**：[.importlinter](../.importlinter) 禁止 `core` 导入 `modules`、`rules`、`evaluation`、`web`。
- **禁止重依赖**：严禁在 `core/` 引入 `torch`、`cv2`、`ultralytics`、`onnxruntime`、`transformers` 等重依赖；`core/geometry.py` 保持纯标准库实现。
- **延迟导出**：`core/__init__.py` 保持 PEP 562 `__getattr__` 延迟导入，确保轻量测试与门禁工具不触发 `redis` 或 `numpy` 初始化。

## 关键不变量与安全红线

- **三条时间轴严禁混用**：严格区分 `local_sec`（源视频轴）、`global_sec`（未结束 `expected_sources` 进度最小值）与 `now`（墙钟仅用于节流/超时）。
- **原子落盘**：所有 JSON 产物必须经 `write_json_atomic()` 或 `BaseStorage._save_json_atomic()` 写入。
- **契约冻结**：`EventTopic` 与 Redis 键前缀严禁私自改名，完整字段见 [API.md](../API.md)。

## 强类型、TDD 与风格

- 全目录受 `ty check` 强类型校验；新增与修改接口须带完整类型标注，严禁使用行内 `# type: ignore`。
- **TDD**：修改同步对齐、事件总线或原子存储逻辑前，先在 [tests/test_core.py](../tests/test_core.py) 编写失败单测（基于 `FakeRedis` 验证下一层真实逻辑），再修改实现。
- 逻辑段（参数校验、数据准备、核心处理、结果返回）间留一个空行；局部变量禁止使用 `data`、`info`、`result`、`tmp`（冻结协议字典键除外），严格对照 [命名规范.md](../命名规范.md)。

## 局部验证

```bash
uv run --no-sync ty check core
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_core.py -v
```
