# 前端应用协作指南（`frontend`）

全局铁律、PR 审查与编码总则见 [根 AGENTS.md](../AGENTS.md)；目录结构与开发代理见 [README.md](README.md)。

## 契约与构建红线

- **跨语言契约冻结**：前后端字段映射（`localSec`、`globalSec`、`totalDuration`、`sourceTimes` 等）严格以 [API.md](../API.md) 第八节为准，严禁擅自改名；`useNotify.ts` 保持 `(时间 → flowId → 开始/结束)` 稳定排序。
- **产物与依赖隔离**：禁止提交 `frontend/dist/` 与 `frontend/node_modules/`；未经明确指令禁止擅自升级 `package.json` 依赖版本。

## 强类型、风格与注释规范

- **强类型**：保持 [tsconfig.json](tsconfig.json) `strict: true` 与 `vue-tsc -b` 零错误，禁止为绕过校验引入无约束 `any`。
- **格式与 lint**：全源码通过 [eslint.config.js](eslint.config.js) 与 Prettier（`npm run format:check`）校验；逻辑段间保持合理空行，CSS 类名保持 `kebab-case`，TS 命名遵循 [命名规范.md](../命名规范.md)。
- **零普通注释**：严禁 `//`、`<!-- -->` 与非 TSDoc `/* */`；仅公开导出函数、接口与组件使用 TSDoc（`/** ... */`）。

## 局部验证

```bash
cd frontend && npm run lint && npm run format:check && npm run build
```

若本地环境未安装 `frontend/node_modules`，须在最终交付说明中如实标注未运行项。
