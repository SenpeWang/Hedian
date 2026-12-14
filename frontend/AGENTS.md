# 前端应用协作指南（`frontend`）

全局铁律与编码规范见 [AGENTS.md](../AGENTS.md)；结构与代理见 [README.md](README.md)。

## 域内硬约束

- **跨语言契约冻结**：前后端字段映射（`localSec`、`globalSec`、`totalDuration`、`sourceTimes` 等）以 [API.md](../API.md) 第八节为准；`useNotify.ts` 保持 `(时间 → flowId → 开始/结束)` 稳定排序。
- **产物与依赖**：禁止提交 `frontend/dist/` 与 `frontend/node_modules/`；未经授权禁止升级 `package.json` 依赖。
- **类型与样式**：保持 [tsconfig.json](tsconfig.json) `strict: true` 与 `vue-tsc -b` 零错误，通过 [eslint.config.js](eslint.config.js) 与 Prettier `format:check`；CSS 类名用 `kebab-case`，TS 命名见 [命名规范.md](../命名规范.md)。

## 局部验证

```bash
cd frontend && npm run lint && npm run format:check && npm run build
```

本地缺少 `frontend/node_modules` 时须在回复中如实标注未运行项。
