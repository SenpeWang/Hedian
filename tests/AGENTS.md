# 测试套件协作指南（`tests`）

全局铁律、PR 审查与编码总则见 [根 AGENTS.md](../AGENTS.md)；用例目录与分层说明见 [README.md](README.md) 与 [integration/README.md](integration/README.md)。

## TDD 与分层原则

- **先写测试再实现**：新增能力或修复缺陷须先补充可复现失败的离线单测，再编写或修正生产代码。
- **测试下一层真实组件**：单测与集成测试优先直接驱动下一层真实对象（如真实状态机、`InferenceSync`、`FlowDataExtractor`、`WSHandler`），仅对 Redis/FastAPI 等外部设施复用 [helpers.py](helpers.py) 轻量替身。
- **严禁重依赖**：`tests/` 内禁止导入 `torch`、`cv2`、`ultralytics`、`onnxruntime` 等重依赖，确保全套件在无 GPU 环境下秒级完成。

## 断言与时效性治理

- **契约优先，禁止造假**：断言公开方法返回值、总线发布事件与落盘 JSON 契约，严禁删除有效用例或放宽断言来掩盖回归。
- **清理过时测试**：每次提交前核对受影响测试是否因实现演进失效，在同批提交中同步更新或移除过时用例。
- **清单同步**：新增、重命名或删除测试文件时，同步更新 `tests/README.md` 或 `tests/integration/README.md`。

## 风格与局部验证

- 遵守零普通注释、Google 风格 docstring、逻辑段空行与具体变量命名（禁止 `data`/`info`/`result`/`tmp`，见 [命名规范.md](../命名规范.md)）。

```bash
uv run --no-sync python -m unittest discover -s tests -v
uv run --no-sync python -m unittest discover -s tests/integration -v
```
