# 端到端逻辑集成测试套件（`tests/integration`）

## 定位与职责边界

`tests/integration/` 在离线无 GPU、无模型权重、无真实 Redis 服务的环境下，将多个核心子系统真实串联起来运行，重点验证跨模块边界的数据流、时序对齐、跨进程锁落盘与规程闭环契约（区别于 `tests/` 根目录下的单模块单元测试）。

## 目录

```text
tests/integration/
├── test_voice_to_rules.py             # 语音组装 -> 纠错与词序提取 -> 规程状态机 -> flow_events.json 落盘
├── test_identity_gaze_violations.py   # 真实 workstations.json -> 角色锁定/离岗/注视检查 -> 违规与信息通报闭环
├── test_sync_and_eval_pipeline.py     # InferenceStreamMiddleware -> InferenceSyncMiddleware 全局对齐 -> FlowDataExtractor 四模态抽取
├── test_behavior_storage_flow.py      # HandRaiser -> 双 BehaviorStorage 并发锁合并 -> 下游规程消费
├── test_ws_push_and_vis_stream.py     # fMP4 文件切分 -> VisStreamForwarder -> WSHandler 二进制帧与重连快照推送
├── test_eval_playback_gating.py       # 落盘四模态 JSON -> 评估播放时钟门控 -> WSHandler 流式直推与报告落盘
└── test_file_replay_alignment.py      # 四模态 JSON 结果文件异步乱序回放 -> 全局水位对齐 -> 规程落盘与 WS 全量投递
```

## 集成链路与验证重点

| 测试文件 | 串联模块链路 | 核心断言契约 |
|---|---|---|
| `test_voice_to_rules.py` | `SentenceAssembler` → `process_transcribed_words` → `RuleRegistry` → `FlowEventRecorder` | 跨段保护词挂起、句内词序（`一回路→请讲→收到`）、抢占顶掉与纠错词驱动绑定 |
| `test_identity_gaze_violations.py` | `load_scene(workstations.json)` → `RoleLock` / `StationMonitor` / `GazeAttentionChecker` → `PersonnelStatusRule` / `InfoNoticeRule` | 真实工位坐标校验、离岗时长回填、三类违规持久化与举手+注视闭环 |
| `test_sync_and_eval_pipeline.py` | `InferenceStreamMiddleware` → `FakeRedis` → `InferenceSyncMiddleware` → `VoiceStorage` / `GazeStorage` / `BehaviorStorage` → `FlowDataExtractor` | `globalSec=min(未结束源)` 节流防泄密、流程自动转发、`done` 哨兵与时间窗证据抽取 |
| `test_behavior_storage_flow.py` | `HandRaiser` → 双实例 `BehaviorStorage`（文件锁 + `merge_events`）→ `InfoNoticeRule` / `SupervisionRule` | 连续帧举手触发、`behavior_key_moments.json` 按时有序无 `.tmp` 残留与下游通知联动 |
| `test_ws_push_and_vis_stream.py` | fMP4 文件 → `VisEncoderMiddleware._read_loop` → `FakeRedis` → `VisStreamForwarder` → `WSHandler` ← `InferenceSyncMiddleware` | 二进制协议头（`[channel][type]`）逐字节一致、后入重连补发双路 `init` 与 `status` 快照、批推送与 `done` 哨兵 |
| `test_eval_playback_gating.py` | 落盘四模态 JSON → `FlowDataExtractor` → `FlowEvaluationManager` → `WSHandler.push_text` / `get_playback_sec` | `playback_sec < end_sec - 0.5` 严格阻塞不提前推送，到位直推 `segment_report_stream`/`segment_report` 并落盘报告与证据窗 |
| `test_file_replay_alignment.py` | 四模态 JSON 源文件回放 → `InferenceStreamMiddleware` + `InferenceSyncMiddleware` + `RuleRegistry` + `FlowEventRecorder` → `WSHandler` | 超前语音受最慢视觉水位约束不泄露、全部源完成后事件零丢失按时序到齐且 `flow_events.json`/`personnel_status_violations.json` 准确落盘 |

## 隔离约定与 CI 集成

- 本目录**不设 `__init__.py`**，使单元测试命令 `discover -s tests` 与集成测试命令 `discover -s tests/integration` 保持天然隔离、互不重复扫描；
- 已作为独立并行 Job（`集成测试`）接入 [.github/workflows/lint.yml](../../.github/workflows/lint.yml)；新增或修改测试文件同样禁止出现 `#` 普通注释。

## 本地验证

```bash
python3 -m unittest discover -s tests/integration -v
```
