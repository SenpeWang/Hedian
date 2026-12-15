## 背景

简要说明本次变更要解决的问题、背景或需求来源。

## 变更内容

- 列出核心改动模块与职责调整

## 行为与接口影响

- 说明是否涉及 HTTP/WS 协议字段、Redis 键、`config.yaml` 参数或跨层依赖变更；无变化请注明「无接口与协议变化」

## 保护区与文档核对清单

- [ ] 未擅自修改保护区（`evaluation/qwen_evaluator.py`、`config.yaml` 既有阈值与模型路径、`data/workstations.json`、`API.md` 冻结字段）
- [ ] 已同步更新受影响的目录 `README.md` / `AGENTS.md` / `API.md`（CI `--strict` 门禁无条件阻断，禁止绕过）
- [ ] 源码与配置文件保持零普通注释，且已通过本地门禁检查

## 验证结果

- 列出本地已执行的门禁与测试命令及实际结果
