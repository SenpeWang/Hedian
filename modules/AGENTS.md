# 多模态感知层协作指南（`modules`）

全局铁律、PR 审查与编码总则见 [根 AGENTS.md](../AGENTS.md)；子模块拓扑见 [README.md](README.md) 及各子目录文档：[tracker](tracker/README.md) · [gaze](gaze/README.md) · [identity](identity/README.md) · [behavior](behavior/README.md) · [voice](voice/README.md)。

## 本层边界与依赖契约

- **继承与通信隔离**：所有业务模块继承 `BaseModule`，仅通过注入的 `EventBus`、`InferenceStream` 与 `PathConfig` 通信，严禁直接写 Web 层或自行拼装结果目录。
- **依赖方向**：[.importlinter](../.importlinter) 禁止 `modules` 导入 `rules`、`evaluation`、`web`；`modules.voice` 禁止依赖 `tracker`/`gaze`/`identity`/`behavior` 任何视觉子模块。
- **纯逻辑隔离与延迟导出**：`modules/identity/station_state.py` 严禁引入 `torch`/`cv2`/`ultralytics`/`onnxruntime`；`modules/__init__.py` 与全部子包 `__init__.py` 保持 PEP 562 `__getattr__` 延迟导出。

## 关键不变量与并发安全

- **跨进程锁**：双进程写入 `behavior_key_moments.json` 必须经 `BehaviorStorage` 文件锁。
- **语音时序不变量**：`voice/` 流式进度按已解码段结束时间上报；`process_transcribed_words()` 必须按关键词在句中的实际出现位置排序输出，保证下游 `NormalCommRule` 序判定正确。

## TDD、强类型与风格

- 修改纯逻辑算法（几何/姿态/在岗状态机/语音分段与拼句）时，先在对应离线单测（`tests/test_behavior_utils.py`、`tests/test_identity_and_gaze.py`、`tests/test_voice_pipeline.py`）或 `tests/integration/` 补用例，再改实现。
- 跨子模块或新增状态流转须带明确类型标注、逻辑段间留空行，禁止使用 `data`、`info`、`result`、`tmp` 等泛化变量名（遵守 [命名规范.md](../命名规范.md)）。

## 局部验证

```bash
uv run --no-sync python -m compileall -q modules
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_behavior_utils.py tests/test_identity_and_gaze.py tests/test_voice_pipeline.py -v
```
