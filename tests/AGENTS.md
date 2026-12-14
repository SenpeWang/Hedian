# 测试套件协作指南（`tests`）

全局铁律与编码规范见 [AGENTS.md](../AGENTS.md)；目录与分层说明见 [README.md](README.md) 与 [integration/README.md](integration/README.md)。

## 域内硬约束

- **分层与替身边界**：`tests/test_*.py` 测单模块契约，`tests/integration/test_*.py` 测跨模块链路；优先驱动下一层真实组件，仅对 Redis/FastAPI 等外部设施复用 [helpers.py](helpers.py) 轻量替身。
- **轻量隔离**：禁止导入 `torch`、`cv2`、`ultralytics`、`onnxruntime` 等重依赖；新增、重命名或删除测试文件须同步更新 `tests/README.md` 或 `tests/integration/README.md`。
- **契约断言**：断言公开返回值、总线事件与落盘 JSON，禁止删用例或放宽断言；提交前清理过时测试。

## 局部验证

```bash
uv run --no-sync python -m unittest discover -s tests -v
uv run --no-sync python -m unittest discover -s tests/integration -v
```
