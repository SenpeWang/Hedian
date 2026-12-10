# 前端应用（`frontend`）

`frontend/` 是基于 Vue 3、TypeScript 与 Vite 的单页监控界面，负责双路 fMP4 媒体播放与主从锁步、WebSocket 实时状态/字幕/通知/流式报告渲染以及管线启停控制。本工程不执行模型推理或服务端持久化，静态构建产物 `frontend/dist/` 由 [web](../web/README.md) 托管。

## 目录

```text
frontend/
├── index.html                # HTML 入口
├── package.json              # 依赖与脚本（dev / build / lint / format）
├── vite.config.ts            # Vite 配置与开发代理（支持 VITE_BACKEND 覆盖）
├── eslint.config.js          # ESLint Flat Config（含 Prettier 兼容规则）
├── tsconfig.json             # TypeScript 编译配置
└── src/
    ├── main.ts               # Vue 挂载入口
    ├── App.vue               # 页面总编排与重置生命周期
    ├── types.ts              # 业务领域类型（FlowEvent / SegCard / VoiceEntry 等）
    ├── style.css             # 全局样式
    ├── env.d.ts              # Vite 客户端与 *.vue 类型声明
    ├── api/
    │   └── pipeline.ts       # startPipeline / stopPipeline / resetPipeline
    ├── media/
    │   ├── wsClient.ts       # WebSocket 重连、二进制/文本路由与播放点上报
    │   ├── mseBuffer.ts      # MSE SourceBuffer 队列、背压、裁剪与 EOS 宽限
    │   ├── slaveSync.ts      # pop 从动路相对 front 主时钟的伺服锁步
    │   ├── rateController.ts # 缓冲水位驱动的播放速率调节
    │   ├── protocol.ts       # 二进制帧解析（parseVisFrame）与报告消息判定
    │   ├── retention.ts      # 报告流式副本释放策略（RetentionCenter）
    │   ├── scheduler.ts      # 统一周期调度器（Scheduler）
    │   ├── metrics.ts        # 运行时指标快照（window.__playbackMetrics）
    │   ├── logger.ts         # 播放内核分级日志
    │   └── types.ts          # 播放内核常量与状态转换表
    ├── composables/
    │   ├── usePlayback.ts    # 管线状态机、主时钟、速率与 WS 消息分发
    │   ├── useTranscript.ts  # 语音字幕池与按播放时刻过滤
    │   ├── useNotify.ts      # 系统通知状态量与事件流
    │   ├── useReports.ts     # 评估卡片流式累积与完成态归档
    │   ├── useTypewriter.ts  # <think> 推理与正文逐字打字机
    │   └── useScrollBottom.ts  # 面板自动滚底
    └── components/
        ├── HeaderBar.vue     # 顶部启停控制与进度条
        ├── VideoPanel.vue    # 双路视频与主从同步视图
        ├── VoicePanel.vue    # 语音字幕与关键词标红面板
        ├── NotifyPanel.vue   # 监控室状态与流程事件面板
        └── ReportPanel.vue   # 评估统计与卡片展示面板
```

## 开发与构建

```bash
cd frontend
npm ci
npm run dev
```

开发代理默认转发 `/start`、`/data`、`/audio`、`/status`、`/api` 到 `http://localhost:5002`，远端后端可通过 `VITE_BACKEND=http://<host>:<port>` 覆盖。构建与规范检查命令：

```bash
npm run lint
npx prettier --check 'src/**/*.{ts,vue}'
npm run build
```

前后端字段契约见 [API.md](../API.md)；命名与注释约束见 [命名规范.md](../命名规范.md)。
