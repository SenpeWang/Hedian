# 合规规程引擎（`rules`）

## 定位与职责边界

`rules/` 运行于 Web 主进程内，订阅 `EventBusMiddleware` 结构化事件流并维护五大核电合规状态机，实时判定流程边界、违规事件并将汇总结果落盘。本目录**仅消费结构化事件**，严禁执行音视频解码、OpenCV/PyTorch 推理或直接操作 Redis 原始流。

## 目录

```text
rules/
├── __init__.py               # 导出 BaseRule / FlowRule / RuleRegistry 与全部规程实现
├── rule_base.py              # BaseRule、FlowRule（FLOW_STARTED/ENDED 生命周期）与 RuleRegistry
├── flow_recorder.py          # FlowEventRecorder：聚合已完成流程并落盘 rules/flow_events.json
├── supervision_rule.py       # SupervisionRule：监护制（请求监护 -> 距离绑定 -> 离开解绑）
├── self_ticket_rule.py       # SelfTicketRule：自唱票（设备九字码登记与新票抢占）
├── info_notice_rule.py       # InfoNoticeRule：信息通报（举手关联、全员视线关注与通报完毕）
├── normal_comm_rule.py       # NormalCommRule：普通沟通（岗位词+请讲、同句应答、新沟通顶掉、50s 超时）
└── personnel_status_rule.py  # PersonnelStatusRule：视线离盘、无人值守与工位离岗违规监控
```

## 规程清单与事件契约

| 规程标识（`name()`） | 触发与判定逻辑 | 订阅主题（`EventTopic`） | 产出事件 / 文件 |
|---|---|---|---|
| `supervision` | `请求监护` 启动，`bind_hold_sec` 距离绑定，`unbind_hold_sec` 解绑 | `VOICE_KEY_MOMENT`、`BEHAVIOR_HAND_RAISED`、`BEHAVIOR_FINGER_SCREEN`、`BEHAVIOR_FINGER_FILE`、`TRACKER_PROXIMITY` | `FLOW_STARTED`、`FLOW_ENDED`、`RULE_KEY_MOMENT` |
| `self_ticket` | 活跃期登记设备九字码读取与唱票证据，新票关闭旧票 | `VOICE_KEY_MOMENT` | `FLOW_STARTED`、`FLOW_ENDED` |
| `info_notice` | `信息通报`/`信息通告` 启动，关联 5s 内举手与 `GAZE_ATTENTION`，`通报完毕` 关闭 | `VOICE_KEY_MOMENT`、`BEHAVIOR_HAND_RAISED`、`GAZE_ATTENTION` | `FLOW_STARTED`、`FLOW_ENDED` |
| `normal_comm` | 岗位词后 3s 内 `请讲` 启动；`收到`、新沟通抢占或 50s 超时关闭 | `VOICE_KEY_MOMENT` | `FLOW_STARTED`、`FLOW_ENDED` |
| `personnel_status` | 离盘（`gaze_away_sec`）、无人值守（`no_people_sec`）、`IDENTITY_AWAY` 离岗回填 | `GAZE_ALERT`、`TRACKER_HEADCOUNT`、`IDENTITY_AWAY` | 实时违规告警、`rules/personnel_status_violations.json` |

对应配置开关与阈值位于 [config.yaml](../config.yaml) 的 `rules.*`、`rules.params.personnel_status.*` 与 `supervision.*`。前 4 类流程起止由 `FlowEventRecorder` 合并写入 `{result_dir}/rules/flow_events.json` 并驱动 [evaluation](../evaluation/README.md)。

## 生产运维与扩展约束

- **自动发现注册**：新增规程时在 `rules/` 新建模块继承 `FlowRule`（或 `BaseRule`）并实现模块级 `register()` 工厂，在 `config.yaml` 增加 `rules.<name>` 开关即可由 `RuleRegistry.discover()` 自动加载（同时须同步 [rules-lifecycle.svg](../assets/rules-lifecycle.svg)）。
- **时序不变量**：`NormalCommRule` 依赖语音模块严格按句内实际词序发布 `VOICE_KEY_MOMENT`，切勿破坏上游词序约束。

## 本地验证

```bash
python3 -m unittest tests/test_rules.py -v
```
