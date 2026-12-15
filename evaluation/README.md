# 合规评估层（`evaluation`）

## 定位与职责边界

`evaluation/` 在业务流程闭环后聚合全模态证据链，并在独立 GPU 子进程中拉起 `Qwen3-8B` 大模型生成合规评分与评语。本目录**不负责实时感知采集或规程状态机判定**；模型流式输出不走帧对齐时钟，而是通过 `direct_fn` 直推前端 WebSocket。

## 目录

```text
evaluation/
├── flow_evaluation_manager.py  # FlowEvaluationManager：监听流程起止事件并调度异步证据抽取与评估
├── flow_data_extractor.py      # FlowDataExtractor：等待对齐进度到位后抽取多模态证据窗
└── qwen_evaluator.py           # QwenEvaluator：独立 GPU 子进程加载 Qwen3 模型流式产出评估报告
```

## 工作链路、配置与产物

1. **事件触发与隔离/取消**：`FlowEvaluationManager` 订阅 `EventTopic.FLOW_STARTED` 与 `EventTopic.FLOW_ENDED`，接收上游传入的 `redis_host` / `redis_port` / `redis_db` 以保障多实例隔离；调用 `reset()` 时会置位当轮取消信号，使在途异步抽取与等待立即中止而不误触大模型推理。
2. **证据等待与抽取**：`FlowDataExtractor.extract()` 检查 Redis `inference:progress` 与 `inference:source_done`，确保启用模块进度已覆盖 `[start_sec, end_sec]`（并支持 `cancel_event` 提前退出）后，从 `{result_dir}/{source}/{source}_key_moments.json` 汇总 `voice`、`tracker`、`gaze`、`behavior` 证据。
3. **显存隔离与直推**：`QwenEvaluator` 按 `app.gpu_map.evaluation` 启动独立子进程加载本地 `evaluation.model_path`（强制离线 `HF_HUB_OFFLINE=1`），经 `direct_fn` 流式推送 `segment_report_stream` 与终态 `segment_report`（前端播放进度到达流程结束时刻即放行，超时 60s 强放行），**进程退出即回收全部约 16GB 显存**。
4. **落盘产物**：流程证据事实写入 `{result_dir}/evaluation/extracted_{flow_type}_{flow_id}.json`；模型原始输出与结构化结果写入 `{result_dir}/qwen/`。

## 生产运维与降级说明

- **模块关闭降级**：在 [config.yaml](../config.yaml) 将 `modules.evaluation: false` 后，Web 进程不创建评估编排器，流程结束后直接跳过大模型推理，可将单卡或低显存环境的显存需求显著降低。
- **离线权重路径**：生产环境须提前就位 `Qwen3-8B` 权重，禁止运行期依赖外网下载。
- 前后端消息格式见 [API.md](../API.md)，前端展示实现见 [frontend/README.md](../frontend/README.md)。

## 本地验证

```bash
python3 -m compileall -q evaluation
```
