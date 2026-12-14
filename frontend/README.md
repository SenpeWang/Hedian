# 前端应用（`frontend`）

## 定位与职责边界

`frontend/` 是基于 Vue 3、TypeScript 与 Vite 的单页监控应用，负责 MSE 双路 fMP4 视频播放与主从锁步、WebSocket 断线重连与状态恢复、实时字幕标红、视线热力图与流程/评估面板渲染。本工程**不执行服务端存储或模型推理**，构建产物 `frontend/dist/` 由 [interfaces](../interfaces/README.md) 托管。

## 目录

```text
frontend/
├── index.html                # HTML 页面入口
├── package.json              # 依赖清单与脚本（dev / build / lint / format / format:check）
├── vite.config.ts            # Vite 构建配置与后端代理（支持 VITE_BACKEND 覆盖）
├── eslint.config.js          # ESLint Flat Config（含 Prettier 规则兼容）
├── tsconfig.json             # TypeScript 编译与严格模式配置
└── src/
    ├── main.ts               # Vue 应用挂载入口
    ├── App.vue               # 页面总编排与刷新 /reset 生命周期
    ├── types.ts              # 领域类型定义（FlowEvent / SegCard / VoiceEntry 等）
    ├── style.css             # 全局样式
    ├── env.d.ts              # Vite 客户端与 *.vue 模块类型声明
    ├── api/
    │   └── pipeline.ts       # startPipeline / stopPipeline / resetPipeline 请求封装
    ├── media/
    │   ├── wsClient.ts       # WebSocket 重连、二进制/JSON 路由与播放进度上报
    │   ├── mseBuffer.ts      # MSE SourceBuffer 队列、背压控制、窗口裁剪与 EOS 宽限
    │   ├── slaveSync.ts      # pop 从动视角相对 front 主时钟的伺服锁步
    │   ├── rateController.ts # 缓冲水位驱动的播放速率自适应调节
    │   ├── protocol.ts       # 二进制帧解析（parseVisFrame）与报告消息路由判定
    │   ├── retention.ts      # 报告流式副本释放策略（RetentionCenter）
    │   ├── scheduler.ts      # 统一周期调度器（Scheduler）
    │   ├── metrics.ts        # 运行时播放指标快照（window.__playbackMetrics）
    │   ├── logger.ts         # 播放内核分级日志
    │   └── types.ts          # 播放内核常量与状态转移契约
    ├── composables/
    │   ├── usePlayback.ts    # 管线状态机、主时钟、速率与 WS 分发中心
    │   ├── useTranscript.ts  # 语音字幕归并池与按播放时刻过滤
    │   ├── useNotify.ts      # 系统通知（实时状态量 vs 跟画面事件流 + 同秒稳定排序）
    │   ├── useReports.ts     # 评估卡片流式累积与完成态归档
    │   ├── useTypewriter.ts  # <think> 推理与正文逐字打字机动画
    │   └── useScrollBottom.ts  # 面板自动滚底控制
    └── components/
        ├── HeaderBar.vue     # 顶部管线启停与进度控制栏
        ├── VideoPanel.vue    # front / pop 双路同步视频视图
        ├── VoicePanel.vue    # 实时字幕与关键词标红面板
        ├── NotifyPanel.vue   # 监控室状态与流程事件面板
        └── ReportPanel.vue   # 合规评估汇总与报告卡片面板
```

## 核心契约与开发代理

- **跨语言契约**：业务类型与前后端字段映射以 [API.md](../API.md)（第八节）为唯一权威源；`useNotify.ts` 严格按 `(时间 → flowId → 开始/结束)` 稳定排序并隔离状态量与事件流。
- **开发调试代理**：`npm run dev` 默认将 `/start`、`/stop`、`/reset`、`/status`、`/api`、`/ws` 等请求转发至 `http://localhost:5002`，远端联调可通过环境变量 `VITE_BACKEND=http://<host>:<port>` 覆盖。
- **运行时可观测性**：播放与锁步内核通过 `window.__playbackMetrics` 暴露缓冲与同步偏差指标，便于生产/测试问题排查。

## 生产构建与代码约束

- **产物托管**：`frontend/dist/` 已列入 `.gitignore`，禁止提交进仓库；每次修改前端代码上线前须在 `frontend/` 执行完整构建。
- **零注释红线**：源码中严禁普通 `//`、`<!-- -->` 与非 TSDoc 注释，导出函数/组件请补全 TSDoc（`/** ... */`），遵循 [命名规范.md](../命名规范.md)。

## 本地验证

```bash
cd frontend
npm ci
npm run lint
npm run format:check
npm run build
```
