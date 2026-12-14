# 基础设施层协作指南（`infra`）

全局铁律与编码规范见 [AGENTS.md](../AGENTS.md)；接口详情见 [README.md](README.md)。

## 域内硬约束

- **依赖边界**：[.importlinter](../.importlinter) 禁止 `infra` 导入任何上层目录及 `torch`/`cv2`/`ultralytics`/`onnxruntime`/`transformers`/`qwen_asr`/`librosa`/`noisereduce`；`infra/geometry.py` 保持纯标准库实现；`infra/__init__.py` 保持 PEP 562 `__getattr__` 延迟导出。
- **原子落盘与保护区**：JSON 产物统一经 `write_json_atomic()` / `BaseStorage._save_json_atomic()` 落盘；禁止修改 [data/workstations.json](../data/workstations.json) 与 [config.yaml](../config.yaml) 保护区数据。
- **类型与 TDD**：全目录受 `ty check` 校验；改配置、路径、场景加载或落盘逻辑前先在 [tests/test_infra.py](../tests/test_infra.py) 补单测（遵循 [命名规范.md](../命名规范.md)）。

## 局部验证

```bash
uv run --no-sync ty check infra
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_infra.py -v
```
