# 应用编排层（`orchestrator`）

## 定位与职责边界

`orchestrator/` 承担系统级应用编排与进程生命周期控制职责：解析 CLI 启动参数、引导或清理 CUDA 动态库环境、按 [config.yaml](../config.yaml) 推导 `expected_sources`、装配 `interfaces/`、`runtime/`、`rules/` 与 `evaluation/`，并在收到 `pipeline.start` 时按 GPU 映射拉起或收尾回收 `perception/` 各推理子进程。

## 目录

```text
orchestrator/
├── __init__.py          # 导出 PipelineOrchestrator、expected_sources、run_cli 与 CUDA 工具
├── cuda_env.py          # setup_nvidia_ld_library_path 与 clear_ld_library_path
└── pipeline_manager.py  # PipelineOrchestrator、子进程模板、视频探测与 CLI 入口装配
```

## 核心职责与工程设计

- **`expected_sources()`**：按 `modules.*` 开关推导全局时钟对齐成员（`gaze` 内嵌于 `tracker`，仅在 `tracker` 启用时计入）。
- **轻量动态加载**：`cv2`、`torch`、`uvicorn` 在函数体内通过 `importlib.import_module()` 按需加载，避免离线单测与 Web 主进程提前引入重推理依赖。
- **进程与显存治理**：`PipelineOrchestrator` 集中管理子进程启停（`stop_pipeline_processes`，先发送 `SIGTERM`，超时未退出时回退 `kill()` 强杀并默认调用 `flow_evaluator.reset()` 取消在途评估；`done` 正常收尾时保留 `finalize()`）、按前缀清理 Redis 键（`clear_redis_state`）、向 `FlowEvaluationManager` 透传 `redis_host` / `redis_port` / `redis_db`、评估直推/对齐分发（`push_direct` / `push_sync`）与流水线收尾（`handle_inference_event`），并通过可注入 `redis_factory` / `process_factory` 支持 100% 离线单测。

## 本地验证

```bash
uv run --no-sync python -m unittest tests/test_orchestrator.py -v
```
