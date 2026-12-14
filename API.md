# 接口文档

> **文档版本** 1.3.0 ｜ **适用分支** `main` ｜ **最后更新** 2026-12-10

本文档是核电站监护制合规检测系统**各层接口契约的唯一权威源**，覆盖 HTTP 控制与媒体路由、WebSocket 双工协议、Redis 跨进程数据结构、`EventTopic` 事件总线以及前端 TypeScript 领域类型。**任何接口改动必须按 [AGENTS.md](AGENTS.md) 要求在同一次提交内同步更新本文档**。

---

## 目录

- [一、阅读指南与版本契约](#一阅读指南与版本契约)
- [二、系统拓扑与部署安全边界](#二系统拓扑与部署安全边界)
- [三、通用约定与幂等语义](#三通用约定与幂等语义)
- [四、HTTP 接口](#四http-接口)
- [五、WebSocket 协议](#五websocket-协议)
- [六、Redis 结构](#六redis-结构)
- [七、事件总线（EventTopic）](#七事件总线eventtopic)
- [八、前端类型与跨语言字段契约](#八前端类型与跨语言字段契约)
- [附录 A：错误码与异常排查](#附录-a错误码与异常排查)
- [附录 B：核心术语表](#附录-b核心术语表)

---

## 一、阅读指南与版本契约

### 1.1 适用读者

| 读者角色 | 重点阅读章节 |
|---|---|
| 前端研发 | §3 通用约定 · §4 HTTP · §5 WebSocket · §8 前端类型契约 |
| 感知模块研发 | §1.3 时间基准 · §6 Redis · §7 事件总线 |
| 规则 / 评估研发 | §1.3 时间基准 · §5.3.2 报告推送时机 · §7 事件总线 |
| 部署运维与联调 | §2 部署与安全边界 · §3.4 超时重试 · §4.2 控制接口副作用与冒烟验证 |

### 1.2 版本策略与协议冻结

当前接口契约版本为 **1.3.0**（版本发布记录见 [Releases](https://github.com/SenpeWang/Hedian/releases)）。

- **破坏性变更**（需评审并升级 MINOR/MAJOR）：删除或重命名已存在路由、Redis 键、事件主题；修改已有字段名、类型、时间单位或收紧取值边界。
- **兼容变更**：新增可选字段、新增路由/事件主题/消息类型、放宽取值范围。

> [!CAUTION]
> **协议字段一旦发布即冻结。** 字符串字典键（如 `"box"`、`"duration"`、`"start_time"`）与前后端约定字段（如 `localSec`、`totalDuration`）均无编译期校验，私自改名会导致运行时静默断链。

### 1.3 三条时间轴（最易混淆，严禁混用）

| 时间轴 | 含义 | 适用位置 |
|---|---|---|
| **源视频播放时间轴** | 视频内容自身播放秒数 | `localSec` · `flow_start_sec` · `sec` |
| **推理侧全局对齐时钟** | 未结束 `expected_sources` 进度的最小值 | `globalSec` |
| **系统墙钟** | 真实世界时间戳（`time.time()`） | 仅用于内部限流/心跳/超时，**禁止写入协议载荷** |

---

## 二、系统拓扑与部署安全边界

### 2.1 分层交互概览

系统总体分层与进程间拓扑见 [architecture.svg](assets/architecture.svg)：各感知模块（`tracker` 含内嵌 `gaze`/`HandRaiser`/默认内嵌 `identity`、`behavior`、`voice`）只经 Redis 与事件主题协作；`rules/` 运行于 Web 主进程；`evaluation/` 在独立 GPU 子进程执行 `Qwen3-8B` 评估并经 `direct_fn` 直推前端。

### 2.2 部署形态与多实例隔离

| 维度 | 生产基线说明 |
|---|---|
| **监听地址** | `0.0.0.0:<port>`（默认 `5002`，可由 `main.py --port` 覆盖） |
| **Redis 隔离** | `config.yaml` 的 `redis.*`，可由 `main.py --redis-db` 覆盖；**同机多实例必须分配独立 `db`** |
| **前端静态托管** | 后端通过 `NoCacheStaticFiles` 挂载 `frontend/dist/`（`html=True`），无需独立 Nginx |
| **媒体文件解析** | `/api/video/{front\|pop}` 硬编码查找 `data/videos/cam<FRONT\|POP>.{mp4,mpg}` |

### 2.3 安全边界

> [!IMPORTANT]
> 本服务**未内置身份认证、权限校验、CORS 策略与 TLS/WSS 加密**，设计前提是运行于受控内网或反向代理之后。严禁将监听端口直接暴露至公网；如经反向代理对外提供服务，代理层必须落实 TLS 终止、访问认证，以及针对 `/ws/data` 的 `Upgrade`/`Connection` 头透传与长连接超时放大（建议 ≥ 300s）。

---

## 三、通用约定与幂等语义

### 3.1 传输与编码

| 项 | 约定 |
|---|---|
| **HTTP 方法** | 仅 `GET` 与 `POST`（控制类接口不接受请求体） |
| **内容编码** | JSON 响应统一 `UTF-8`（`application/json`）；源视频为 `video/mp4` |
| **静态资源缓存** | 强制 `Cache-Control: no-cache, no-store, must-revalidate`、`Pragma: no-cache`、`Expires: 0` |

### 3.2 错误响应与业务状态区分

错误响应统一格式：

```json
{ "error": "<可读错误描述>" }
```

- `200`：请求已受理并执行；
- `404`：请求的视频资源不存在；
- `422`：请求参数格式不合法（FastAPI 自动返回）。

> [!WARNING]
> **控制类接口不以 HTTP 状态码表达业务冲突。** 例如流水线已运行时调用 `POST /start` 仍返回 HTTP `200`，响应体为 `{"status":"already_running"}`，调用方必须校验响应 JSON 中的 `status` 字段。

### 3.3 幂等性与超时重试策略

| 接口类别 | 幂等性 | 超时与重试建议 |
|---|---|---|
| `POST /start` | 幂等（运行中拒绝重复启动） | 超时 ≥ 10s；**禁止自动重试** |
| `POST /stop` | 幂等（未运行时返回 `terminated_processes: 0`） | 超时 ≥ 10s（含子进程终止与 Redis 清理）；禁止并发重试 |
| `POST /reset` | 幂等（结果一致） | 超时 ≥ 10s；仅用于前端刷新或彻底清场 |
| `GET` 查询接口 | 天然幂等 | 超时 5s，可安全重试 |
| `/api/video/*` | 天然幂等 | 支持 HTTP Range `206`，由浏览器播放器分段拉取 |
| `WS /ws/data` | 长连接 | 客户端负责断线重连；建连后服务端自动补发状态快照 |

---

## 四、HTTP 接口

### 4.1 路由总览

| # | 方法 | 路径 | 用途 | 幂等 |
|---|---|---|---|---|
| 1 | `POST` | `/start` | 启动推理流水线 | 是 |
| 2 | `POST` | `/stop` | 停止流水线并清理运行键 | 是 |
| 3 | `POST` | `/reset` | 停止并清空 Redis 整库及可视化缓存 | 是 |
| 4 | `GET` | `/status` | 查询流水线状态与在线客户端数 | 是 |
| 5 | `GET` | `/api/config` | 读取当前合并后的完整运行配置 | 是 |
| 6 | `GET` | `/api/modules` | 读取各感知与业务模块开关 | 是 |
| 7 | `GET` | `/api/video/front` | 拉取正面视角源视频（支持 Range 206） | 是 |
| 8 | `GET` | `/api/video/pop` | 拉取操作盘视角源视频（支持 Range 206） | 是 |
| 9 | `WS` | `/ws/data` | 双工实时媒体与事件通道 | — |

### 4.2 控制类接口

#### 4.2.1 `POST /start`

- **请求**：无参数、无请求体。
- **响应**：

```json
{ "status": "started" }
```

| `status` 取值 | 含义 |
|---|---|
| `started` | 本次成功清空旧库并触发新一轮流水线 |
| `already_running` | 流水线已在运行，本次调用无副作用 |

- **成功启动副作用（顺序执行）**：`flushdb()` 清空整库 → 重置 `WSHandler` → 写入 `pipeline:start_signal`（`ex=3600`）→ 生成 `run_id`（`YYYYmmdd_HHMMSS`）→ 重置 `InferenceSyncMiddleware` → 发布 `pipeline.start`（含 `run_id`）→ 状态置为 `running`。

#### 4.2.2 `POST /stop`

- **响应**：

```json
{ "status": "stopped", "terminated_processes": 2 }
```

- **副作用**：终止全部推理子进程 → 按前缀删除 `inference:*` / `module:*` / `pipeline:*`（**不清空无关整库，保留非前缀键**）→ 重置 `InferenceSyncMiddleware` → 状态置为 `idle` → 通过 WebSocket 下发 `{"source":"done","tag":"stop","data":{"reason":"user_stopped"}}`。

#### 4.2.3 `POST /reset`

- **响应**：

```json
{ "status": "reset", "terminated_processes": 0 }
```

- **副作用**：终止推理子进程 → `flushdb()` 清空整库 → 重置 `InferenceSyncMiddleware` → 调用 `ws_handler.clear_vis_cache()` 清空可视化 init 缓存 → 状态置 `idle`（**不发送 WebSocket `done` 消息**，适配页面刷新复位）。

#### 4.2.4 `/start`、`/stop`、`/reset` 副作用对比

| 动作 | `/start` | `/stop` | `/reset` |
|---|:---:|:---:|:---:|
| 终止运行中推理子进程 | — | 是 | 是 |
| 清理 Redis | **`flushdb()` 清整库** | 仅删 `inference:*` / `module:*` / `pipeline:*` | **`flushdb()` 清整库** |
| 清空 WebSocket 状态 / 视觉 init 缓存 | 清状态 | — | 清状态与视觉缓存 |
| 发布 `pipeline.start` & 置 `pipeline:start_signal` | 是 | — | — |
| 发送 WebSocket `done` 通知 | — | 是 | **无** |
| 最终状态 | `running` | `idle` | `idle` |

**运维冒烟验证序列**：

```bash
curl -s http://127.0.0.1:5002/status
curl -s http://127.0.0.1:5002/api/modules
curl -s -X POST http://127.0.0.1:5002/start
curl -s -X POST http://127.0.0.1:5002/stop
```

### 4.3 查询与媒体接口

- **`GET /status`**：返回 `{ "pipeline": "idle" | "running", "ws_clients": <int >= 0> }`。
- **`GET /api/config`**：返回当前生效的配置字典。
- **`GET /api/modules`**：返回 `{ "modules": { "gaze": true, "voice": true, "tracker": true, "identity": true, "personnel_status": true, "info_notice": true, "behavior": true, "evaluation": true } }`。`evaluation: false` 时不实例化评估编排器；感知模块关闭时对应子进程不拉起且自动剔除 `expected_sources`。
- **`GET /api/video/front` ｜ `GET /api/video/pop`**：流式返回 `data/videos/camFRONT.{mp4,mpg}` / `data/videos/camPOP.{mp4,mpg}`（`Content-Type: video/mp4`，支持 Range 206），不存在时返回 `404`。
- **静态资源兜底**：`/` 挂载 `frontend/dist/`（SPA，`html=True`）。

---

## 五、WebSocket 协议

### 5.1 连接生命周期

- **端点**：`ws://<host>:<port>/ws/data`
- **建连快照**：服务端在建连后立即补发 `{ "source": "status", ... }` 状态快照恢复进度。
- **重连与刷新**：客户端负责断线重连；页面加载时先调用 `POST /reset` 再建立连接以保证从干净状态起步。

### 5.2 下行二进制视频帧

| 字节偏移 | 长度 | 字段 | 取值说明 |
|---|---|---|---|
| `0` | 1 字节 | `channel` | `0` = `front`（正面），`1` = `pop`（操作盘） |
| `1` | 1 字节 | `type` | `0` = `init`（`ftyp+moov`，首段必先喂 MSE），`1` = `media`（`moof+mdat`），`2` = `end` |
| `2..N+1` | N 字节 | `payload` | fMP4 二进制分片 |

帧长不足 2 字节或 `channel`/`type` 非法时，前端 `parseVisFrame()` 返回 `null` 并丢弃该帧而不中断连接。

### 5.3 下行 JSON 文本消息

按顶层 `source` 字段路由：

| `source` | 触发时机 | 核心载荷字段 |
|---|---|---|
| `status` | 建连补发快照 | `totalDuration` · `globalSec` · `status` |
| `done` | 流水线完成或 `/stop` | `tag` · `data.reason` |
| `segment_report_stream` | 大模型评估增量出字 | `localSec` · `tag` · `data`（含 `flow_id` · `chunk`） |
| `segment_report` | 单次评估终态汇总 | `localSec` · `tag` · `data`（含 `flow_id` · `flow_type` · `score` · `report_text` · `flow_continue_sec`） |
| *（无 `source`）* | 推理过程中批量推送 | **batch 结构化事件批次**（见下表） |

#### 5.3.1 `batch` 结构化数据批次

```json
{
  "globalSec": 12.5,
  "totalDuration": 644.2,
  "sourceTimes": {
    "front": 13.1,
    "pop": 12.8,
    "voice": 95.0
  },
  "flow_start": [
    {
      "localSec": 95.5,
      "tag": "flow_start",
      "data": { "flow_id": 1, "flow_type": "supervision", "flow_start_sec": 95.5 }
    }
  ],
  "flow_end": [
    {
      "localSec": 130.2,
      "tag": "flow_end",
      "data": { "flow_id": 1, "flow_type": "supervision", "flow_end_sec": 130.2, "flow_continue_sec": 34.7 }
    }
  ],
  "voice": [
    {
      "localSec": 95.5,
      "tag": "text",
      "data": { "text": "一回路请讲", "keys": ["一回路", "请讲"] }
    }
  ],
  "tracking": [
    {
      "localSec": 60.0,
      "tag": "PEOPLE_COUNT_UPDATE",
      "data": { "count": 3, "state_alert": "" }
    }
  ],
  "gaze": [
    {
      "localSec": 60.0,
      "data": { "has_heads": true, "heads_count": 3, "any_in_roi": true, "away_duration": 0.0 }
    }
  ],
  "behavior": [
    {
      "localSec": 113.4,
      "tag": "FINGER_FILE",
      "data": { "role": "操作员", "contain_ratio": 0.88 }
    },
    {
      "localSec": 141.3,
      "tag": "FINGER_SCREEN",
      "data": { "role": "机组长", "overlap_ratio": 0.0, "min_dist": 7.9 }
    }
  ]
}
```

**前后端展示语义严格二分**：

| 批次字段 | 去向面板 | 同步语义 | 说明 |
|---|---|---|---|
| `tracking` / `gaze` | 系统通知栏 · **状态量** | **实时展示** | 收到即刷新监控室人数与关注状态，不被播放进度卡住 |
| `flow_start` / `flow_end` / `behavior` | 系统通知栏 · **事件流** | **跟画面（`sec ≤ 播放时刻`）** | 合并后按时间线呈现，流程通知同秒按 `(时间 → flow_id → 开始/结束)` 稳定排序 |
| `voice` | 实时字幕面板 | 跟画面 | 按秒归并，命中关键词标红高亮 |

- **`behavior` 标签与载荷**：`HAND_RAISED`（举手，含 `operator` / `track_id`）、`FINGER_SCREEN`（指屏，含 `role` / `overlap_ratio` / `min_dist`）、`FINGER_FILE`（指文件，含 `role` / `contain_ratio`），所有项均含 `state` 与 `frame_id`；`role` 取值为 `机组长` / `操作员` / `机组长和操作员` / `null`。
- **`flow_type` 枚举**：`supervision`（监护制）· `self_ticket`（自唱票）· `info_notice`（信息通报）· `normal_comm`（普通沟通）。

#### 5.3.2 评估报告推送时机控制

评估报告由 `evaluation/` 经 `direct_fn` 直推前端，**必须等待前端上报 `播放进度 ≥ 流程结束时刻` 才放行对应 chunk**；若前端长时间未连或未上报，**超时 60s 强制放行**，防止评估任务永久阻塞。

### 5.4 上行播放进度汇报

```json
{ "type": "playback_progress", "current_sec": 12.5 }
```

用于多端/主从进度对齐及触发 §5.3.2 评估报告推送门槛。

---

## 六、Redis 结构

| 键名 | 类型 | 字段 / 格式 | 用途 | TTL |
|---|---|---|---|---|
| `inference:progress` | Hash | field = `大类.细粒度`（如 `tracker.tracking`），value = `str(local_sec)` | 各推理源当前进度 | 无 |
| `inference:snapshot` | Hash | field = `module_name`，value = JSON | 各模块最新状态快照（断连补发用） | 无 |
| `inference:results:all` | Stream | `local_sec` · `counter` · `payload`（含 `source` 的 JSON） | 对齐前结构化事件汇总流 | 无 |
| `inference:source_done` | Hash | field = `大类.细粒度`，value = 结束时刻 `sec` | 推理源完成标记 | 无 |
| `inference:vis_stream:{front\|pop}` | Stream | `type` ∈ `init`/`media`/`end` · `data`（bytes） | fMP4 视觉流分片缓冲 | 无 |
| `pipeline:start_signal` | String | 启动时间戳 | 流水线启动信号标记 | `3600s` |
| `module:events:{topic}` | Stream | `payload`（JSON `{type,data,ts}`） | `EventBusMiddleware` 主题事件总线 | 无 |

`inference:progress` 细粒度命名样例：`tracker.tracking`、`gaze.gaze`、`identity.identity`、`behavior.video_pop`、`voice.voice`。

---

## 七、事件总线（EventTopic）

事件主题常量统一定义于 [runtime/event_bus.py](runtime/event_bus.py)，主题值统一遵循小写点分格式 `<发布者>.<语义>`，Stream 消息体为 `{ "type": "<topic>", "data": { }, "ts": 0.0 }`：

| 常量 | 主题值 | 发布方 | 订阅方 |
|---|---|---|---|
| `VOICE_KEY_MOMENT` | `voice.key_moment` | `voice` | `supervision` · `self_ticket` · `normal_comm` · `info_notice` |
| `TRACKER_PROXIMITY` | `tracker.proximity` | `tracker` | `supervision` |
| `TRACKER_HEADCOUNT` | `tracker.headcount` | `tracker` | `personnel_status` |
| `BEHAVIOR_HAND_RAISED` | `behavior.hand_raised` | `behavior`（由 `tracker` 触发落盘并发布） | `supervision` · `info_notice` · `behavior` |
| `BEHAVIOR_FINGER_SCREEN` | `behavior.finger_screen` | `behavior` | `supervision` |
| `BEHAVIOR_FINGER_FILE` | `behavior.finger_file` | `behavior` | `supervision` |
| `GAZE_ATTENTION` | `gaze.attention` | `gaze` | `info_notice` |
| `GAZE_ALERT` | `gaze.alert` | `gaze` | `personnel_status` |
| `IDENTITY_ROLE` | `identity.role` | `identity`（独立进程模式） | — |
| `IDENTITY_AWAY` | `identity.away` | `tracker` / `identity` | `personnel_status` |
| `FLOW_STARTED` | `flow.started` | 各流程规则状态机 | `InferenceSyncMiddleware` · `flow_recorder` · `evaluation` · `tracker` · `gaze` |
| `FLOW_ENDED` | `flow.ended` | 各流程规则状态机 | 同上 |
| `RULE_KEY_MOMENT` | `rule.key_moment` | 规则层 | `tracker` |
| `SAVE_KEY_MOMENTS` | `save.key_moments` | 预留触发 | 各感知模块（经 `BaseModule` 统一订阅） |
| *（非 `EventTopic`）* | `pipeline.start` | `http_server` | `orchestrator` |

---

## 八、前端类型与跨语言字段契约

领域类型定义于 `frontend/src/types.ts`，协议解析与消息判别定义于 `frontend/src/media/protocol.ts`：

| TypeScript 类型 | 核心字段 | 字段类型 |
|---|---|---|
| `FlowType` | — | `'supervision' \| 'self_ticket' \| 'info_notice' \| 'normal_comm'` |
| `FlowEvent` | `sec` · `flowType` · `name` · `color` · `isStart` · `flowId?` | `number` · `FlowType` · `string` · `string` · `boolean` · `number?` |
| `BehaviorEvent` | `sec` · `tag` · `name` · `color` | `number` · `string` · `string` · `string` |
| `NotifyEvent` | `sec` · `text` · `color` · `key` | `number` · `string` · `string` · `string` |
| `VoiceEntry` | `sec` · `text` · `keys` | `number` · `string` · `string[]` |
| `SegCard` | `flowId` · `flowType` · `score` · `reportText` · `continueSec` · `collapsed` · `streamBuffer` · `streaming` | `string` · `FlowType` · `number` · `string` · `number\|string` · `boolean` · `string` · `boolean` |
| `GazeState` | `hasHeads` · `headsCount` · `anyInRoi` · `awayDuration` | `boolean` · `number` · `boolean` · `number` |
| `PeopleState` | `count` · `alert` · `alertColor` | `number\|string` · `string` · `string` |

**消息路由判据**：
- `isStreamMsg`：`source === 'segment_report_stream'` \| `type === 'report_stream'` \| `source === 'stream'`
- `isTerminalMsg`：`source === 'segment_report'` \| `type === 'report'` \| `source === 'report'`

**跨语言字段映射约定**（协议层允许后端 `snake_case` ↔ 前端 `camelCase` 映射，禁止修改原键名）：
`flow_type` ↔ `flowType` · `flow_id` ↔ `flowId` · `heads_count` ↔ `headsCount` · `away_duration` ↔ `awayDuration`。

---

## 附录 A：错误码与异常排查

| HTTP 状态 | `error` 字段内容 | 触发原因 | 处置方式 |
|---|---|---|---|
| `404` | `front video not found` | `data/videos/camFRONT.{mp4,mpg}` 均缺失 | 按命名放置正面视频文件 |
| `404` | `pop video not found` | `data/videos/camPOP.{mp4,mpg}` 均缺失 | 按命名放置操作盘视频文件 |
| `422` | FastAPI 内建校验结构 | 请求格式或参数类型不合法 | 对照接口定义核查请求构造 |

---

## 附录 B：核心术语表

| 术语 | 释义 |
|---|---|
| **flow（流程）** | 一次完整规程执行闭环，由规则状态机判定边界并分配唯一递增 `flow_id` |
| **source** | 进度上报最小粒度单元（如 `tracker.tracking`、`voice`、`behavior.video_pop`） |
| **globalSec** | 推理侧全局对齐时钟，等于未结束 `expected_sources` 进度的最小值 |
| **localSec** | 源视频播放时间轴上的秒数 |
| **batch** | 服务端经 WebSocket 定期聚合推送的一次结构化数据批次 |
| **snapshot（快照）** | WebSocket 建连时主动补发的当前运行态，用于刷新恢复 |
| **状态量 / 事件流** | 前端通知栏两类数据：前者收到即刷新，后者严格随视频播放时刻展现 |
