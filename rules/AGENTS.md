# 合规规程引擎协作指南（`rules`）

全局铁律、PR 审查与编码总则见 [根 AGENTS.md](../AGENTS.md)；规程清单与事件契约见 [README.md](README.md)。

## 本层边界与依赖契约

- **纯逻辑隔离**：`rules/` 运行于 Web 主进程内，[.importlinter](../.importlinter) 禁止导入 `modules`、`evaluation`、`web` 及任何音视频/深度学习重依赖。
- **规程间解耦**：`supervision_rule`、`self_ticket_rule`、`personnel_status_rule`、`info_notice_rule`、`normal_comm_rule` 五个具体规程实现互不导入。

## 状态机与契约约束

- 新增规程须继承 `FlowRule`（或 `BaseRule`）并实现模块级 `register()` 工厂供 `RuleRegistry.discover()` 自动加载。
- 严禁改动 `FLOW_STARTED`、`FLOW_ENDED`、`RULE_KEY_MOMENT` 等冻结协议字段（见 [API.md](../API.md)）；变更状态流转逻辑须同步更新 [rules-lifecycle.svg](../assets/rules-lifecycle.svg)。

## 强类型、TDD 与风格

- 全目录受 `ty check` 校验；新增或修改规则分支（超时、抢占、距离绑定）前，先在 [tests/test_rules.py](../tests/test_rules.py) 与 [tests/integration/test_voice_to_rules.py](../tests/integration/test_voice_to_rules.py) 编写离线失败单测。
- 逻辑段间保留空行；事件与流程对象采用 `voice_event`、`flow_event`、`closing_flow_id` 等具名变量，禁止 `data`/`info`/`result`/`tmp`（对照 [命名规范.md](../命名规范.md)）。

## 局部验证

```bash
uv run --no-sync ty check rules
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_rules.py tests/integration/test_voice_to_rules.py -v
```
