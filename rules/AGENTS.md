# 合规规程引擎协作指南（`rules`）

全局铁律与编码规范见 [AGENTS.md](../AGENTS.md)；规程清单见 [README.md](README.md)。

## 域内硬约束

- **纯逻辑与解耦**：[.importlinter](../.importlinter) 禁止 `rules` 导入 `perception`/`evaluation`/`interfaces`/`orchestrator` 及任何重依赖；五大具体规程文件彼此独立互不导入。
- **扩展与契约**：新增规程继承 `FlowRule`/`BaseRule` 并提供模块级 `register()` 工厂；保持 `FLOW_STARTED`/`FLOW_ENDED`/`RULE_KEY_MOMENT` 协议键（[API.md](../API.md)）；变更状态流转同步更新 [rules-lifecycle.svg](../assets/rules-lifecycle.svg)。
- **类型与 TDD**：全目录受 `ty check` 校验；改动超时、抢占或绑定分支前先在 [tests/test_rules.py](../tests/test_rules.py) 与 [tests/integration/test_voice_to_rules.py](../tests/integration/test_voice_to_rules.py) 补失败单测。

## 局部验证

```bash
uv run --no-sync ty check rules
uv run --no-sync lint-imports
uv run --no-sync python -m unittest tests/test_rules.py tests/integration/test_voice_to_rules.py -v
```
