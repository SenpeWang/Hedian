# 合规评估层（`evaluation`）

`evaluation/` 在流程结束后汇总多模态证据链，在独立 GPU 子进程中调用 Qwen3 大模型对单次流程合规性打分，并将推理与思考过程实时直推至前端。本目录不负责实时音视频采集或规则状态机判定。

## 目录

```text
evaluation/
├── flow_evaluation_manager.py  # FlowEvaluationManager：监听 FLOW_STARTED/FLOW_ENDED，调度异步提取与大模型评估
├── flow_data_extractor.py      # FlowDataExtractor：等待模块进度到位并抽取流程时间窗内的各模块事件
└── qwen_evaluator.py           # QwenEvaluator：在独立子进程加载 Qwen3 模型流式生成评估报告
```

## 工作流程

1. **流程触发**：`FlowEvaluationManager` 订阅 `EventTopic.FLOW_STARTED` 与 `EventTopic.FLOW_ENDED`，流程结束时调度异步证据抽取与评估任务。
2. **证据抽取**：`FlowDataExtractor.extract()` 检查 Redis `inference:progress` 与 `inference:source_done`，按 `[start_sec, end_sec]` 从各启用模块结果目录读取 `{source}/{source}_key_moments.json`（覆盖 `voice`、`tracker`、`gaze`、`behavior`）。
3. **子进程推理与直推**：`QwenEvaluator` 按 `app.gpu_map.evaluation` 启动独立子进程加载 `evaluation.model_path`（离线模式 `HF_HUB_OFFLINE=1`），流式产出的 token 经 `direct_fn` 以 `segment_report_stream` / `segment_report` 直推前端（绕过帧对齐时钟）；子进程退出后自动释放全部显存。
4. **落盘产物**：提取后的流程事实保存在 `{result_dir}/evaluation/extracted_{flow_type}_{flow_id}.json`，模型原始输出与结构化评估报告保存在 `{result_dir}/qwen/`。

## 配置与接口

- [config.yaml](../config.yaml) 中 `evaluation.model_path` 指定本地 Qwen3 模型权重目录，`app.gpu_map.evaluation` 指定推理 GPU。
- 前后端流式报告消息格式详见 [API.md](../API.md)；前端打字机与报告卡片消费实现见 [frontend/README.md](../frontend/README.md)。
