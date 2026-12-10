# 合规规程引擎（`rules`）

`rules/` 运行在 Web 主进程内，订阅 `EventBus` 事件流识别核电站监护制相关业务流程与违规行为，并将流程记录与违规明细落盘到运行结果目录。本目录只消费结构化事件，不直接执行视频解码或模型推理。

## 目录

```text
rules/
├── __init__.py               # 导出 BaseRule / FlowRule / RuleRegistry 与全部制度类
├── rule_base.py              # BaseRule、FlowRule（FLOW_STARTED/FLOW_ENDED 公共生命周期）与 RuleRegistry
├── flow_recorder.py          # FlowEventRecorder：汇总已完成流程并落盘 rules/flow_events.json
├── supervision_rule.py       # SupervisionRule：监护制（请求监护 -> 距离绑定 -> 离开解绑）
├── self_ticket_rule.py       # SelfTicketRule：自唱票流程
├── info_notice_rule.py       # InfoNoticeRule：信息通报（举手、关注、通报完毕）
├── normal_comm_rule.py       # NormalCommRule：普通沟通（岗位词 + 请讲、同句应答、50s 超时）
└── personnel_status_rule.py  # PersonnelStatusRule：人员状态与违规监控
```

## 制度清单与契约

| 制度标识（`name()`） | 触发 / 判定逻辑 | 订阅主题（`EventTopic`） | 产出事件 / 文件 |
|---|---|---|---|
| `supervision` | `请求监护` 启动，`bind_hold_sec` 绑定，`unbind_hold_sec` 离开关闭 | `VOICE_KEY_MOMENT`、`BEHAVIOR_HAND_RAISED`、`BEHAVIOR_FINGER_SCREEN`、`BEHAVIOR_FINGER_FILE`、`TRACKER_PROXIMITY` | `FLOW_STARTED`、`FLOW_ENDED`、`RULE_KEY_MOMENT` |
| `self_ticket` | 活跃流程内登记设备九字码读取，新票关闭旧票 | `VOICE_KEY_MOMENT` | `FLOW_STARTED`、`FLOW_ENDED` |
| `info_notice` | `信息通报` / `信息通告` 启动，关联 5s 内举手与 `GAZE_ATTENTION`，`通报完毕` 关闭 | `VOICE_KEY_MOMENT`、`BEHAVIOR_HAND_RAISED`、`GAZE_ATTENTION` | `FLOW_STARTED`、`FLOW_ENDED` |
| `normal_comm` | 岗位词（`一回路`/`二回路`/`机组长`）后 3s 内 `请讲` 启动；`收到`、新沟通或 50s 超时关闭 | `VOICE_KEY_MOMENT` | `FLOW_STARTED`、`FLOW_ENDED` |
| `personnel_status` | 视线离盘台（`gaze_away_sec`）、无人值守（`no_people_sec`）、工位离岗回填 | `GAZE_ALERT`、`TRACKER_HEADCOUNT`、`IDENTITY_AWAY` | `rules/personnel_status_violations.json` |

所有流程类制度的起止事件均由 `FlowEventRecorder` 统一合并并写入 `{result_dir}/rules/flow_events.json`。对应阈值配置位于根 [config.yaml](../config.yaml) 的 `rules.*`、`rules.params.personnel_status.*` 与 `supervision.*`。

## 扩展与用法

```python
from rules import RuleRegistry

registry = RuleRegistry()
registry.discover(config_dict)
```

新增制度时在 `rules/` 下新建模块并继承 `FlowRule`（或 `BaseRule`），提供 `register()` 工厂函数并在 [config.yaml](../config.yaml) 增加对应 `rules.<name>` 开关即可被 `RuleRegistry.discover()` 自动发现。

## 验证

```bash
python3 -m unittest tests/test_rules.py -v
```
