<div align="center">

![核电站监护制合规检测系统](assets/banner.svg)

# 核电站监护制合规检测系统

面向核电站主控室的双路音视频多模态合规实时检测、规程状态机判定与大模型证据链评估平台。  
通过进程隔离感知、三时间轴硬同步与 MSE 双路锁步播放，实现从音视频流采集到合规报告落盘的全链路工程闭环。

[![CI](https://github.com/SenpeWang/Hedian/actions/workflows/lint.yml/badge.svg)](https://github.com/SenpeWang/Hedian/actions/workflows/lint.yml)
[![Commitlint](https://github.com/SenpeWang/Hedian/actions/workflows/commitlint.yml/badge.svg)](https://github.com/SenpeWang/Hedian/actions/workflows/commitlint.yml)
[![Release](https://img.shields.io/github/v/release/SenpeWang/Hedian?label=Release)](https://github.com/SenpeWang/Hedian/releases)
![Python](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.139-009688?logo=fastapi&logoColor=white)
![Vue 3](https://img.shields.io/badge/Vue-3.5-4FC08D?logo=vuedotjs&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-6.x%2B-DC382D?logo=redis&logoColor=white)

[核心特性](#核心特性) · [系统架构](#系统架构) · [快速开始](#快速开始) · [生产部署与安全](#生产部署与安全基线) · [配置与接口](#配置与接口总览) · [项目结构](#项目结构与文档导航) · [开发与贡献](#开发与贡献指南)

</div>

---

## 核心特性

- **双路多模态硬同步与三时间轴隔离**：严格隔离源视频时间轴 `localSec`、推理对齐时钟 `globalSec` 与墙钟 `now`；前端通过 WebSocket + MSE 保持 `front` 主时钟与 `pop` 从动视角锁步，同秒流程通知按 `(时间 → flow_id → 开始/结束)` 稳定排序。
- **五大核电合规规程状态机**：基于 `RuleRegistry` 自动发现并运行在 Web 主进程内，覆盖监护制、自唱票、信息通报、普通沟通与人员状态监控，只消费 `EventBusMiddleware` 结构化事件，不耦合重推理依赖。
- **块级流式语音与词序不变量**：采用 `ffmpeg` PCM 增量拉流 + 固定/VAD 切片 + Qwen3-ASR 字级对齐，O(1) 环形缓冲解耦音频时长，自动派生保护词并按句内实际出现位置排序输出，保障状态机判定时序。
- **双卡进程隔离与大模型显存零常驻**：`TrackerModule`（含内嵌 `Gaze` / `HandRaiser` / `Identity`）驻留 GPU 0，`BehaviorModule` 与 `VoiceModule` 驻留 GPU 1；流程闭环后拉起独立 GPU 子进程运行 `Qwen3-8B` 评估并经 `direct_fn` 直推前端，退出即释放全部显存。
- **企业级工程门禁与离线测试覆盖**：`uv` 锁定开发工具链，CI 强制校验 `ruff`（规则 + 格式）、`ty` 静态类型、`import-linter` 跨层边界、零普通注释、文档/SVG 一致性、`Prettier` / `ESLint` / `vue-tsc`、`commitlint` 与 84 项离线单元/集成测试。

### 技术栈一览

| 层级 | 核心技术与组件 |
|---|---|
| **后端与通信总线** | Python 3.10 · FastAPI 0.139 · Uvicorn · Redis 6.x+（Stream + Hash）· `ffmpeg` fMP4 |
| **前端与媒体播放** | Vue 3.5 · TypeScript 5.8（`strict: true`）· Vite 6 · MSE 双路锁步内核 |
| **多模态感知引擎** | YOLO11 检测 · YOLO26s 姿态 · OC-SORT · Gazelle ONNX 视线 · InsightFace 人脸 · MediaPipe 21 点 · Qwen3-ASR + ForcedAligner |
| **规程与合规评估** | 五大规程状态机（Web 主进程）· Qwen3-8B 独立 GPU 子进程证据链合规评估 |
| **工程质量与门禁** | `uv` · `ruff` · `ty` · `import-linter` · `unittest` · ESLint · Prettier · `vue-tsc` · `commitlint` |

---

## 系统架构

![系统整体架构](assets/architecture.svg)

**架构核心边界**

- **总线与时钟解耦**：各感知子进程只向 `EventBusMiddleware` 发布结构化事件并向 `InferenceStreamMiddleware` 上报进度（由 `InferenceSyncMiddleware` 全局聚合）；停用任一模块会自动退出 `expected_sources` 对齐集合，不阻塞全局 `globalSec` 推进与流水线完结判定。
- **进程与 GPU 隔离**：`TrackerModule` 独占 **GPU 0** 并在同进程内复用前向结果承载 `Gaze`、`HandRaiser` 与默认内嵌的 `Identity（embedded: true）`；`BehaviorModule` 与 `VoiceModule` 运行于 **GPU 1**；`evaluation/` 按需拉起独立子进程执行 `Qwen3-8B` 推理，退出即回收全部显存。
- **服务常驻与状态恢复**：所有推理流水线均作为 Web 主进程的子进程运行（附带父进程存活守护），单路推理异常不影响 FastAPI Web 面；Redis 维护运行快照，客户端重连 `/ws/data` 自动补发恢复。

| 模块 | 核心职责 | 关键技术与运行形态 | 域级文档 |
|---|---|---|---|
| **Tracker** | 正面视角跟踪与调度 | YOLO11 + YOLO26s + OC-SORT 多目标跟踪、距离监控与 `front` 流输出（独立子进程） | [perception/tracker/README.md](perception/tracker/README.md) |
| **Gaze** | 头部与视线关注度 | 头部检测 + Gazelle ONNX 视线估计、`ROI` 判定与离盘告警（内嵌于 `Tracker`） | [perception/gaze/README.md](perception/gaze/README.md) |
| **Identity** | 人员身份与工位监控 | InsightFace 人脸锁定 + `workstations.json` 离岗防抖（默认内嵌于 `Tracker`，支持独立进程） | [perception/identity/README.md](perception/identity/README.md) |
| **Behavior** | 举手与操作盘指向识别 | `camFRONT` 举手（`HandRaiser`）与 `camPOP` 指屏/指文件识别及角色判别（独立子进程） | [perception/behavior/README.md](perception/behavior/README.md) |
| **Voice** | 块级流式语音识别 | `ffmpeg` PCM 拉流 + 在线切片 + Qwen3-ASR 字级时间对齐 + 跨段保护词成句（独立子进程） | [perception/voice/README.md](perception/voice/README.md) |
| **Rules** | 五大规程状态机 | 监护制、自唱票、信息通报、普通沟通与人员状态监控，驻留 Web 主进程消费事件流 | [rules/README.md](rules/README.md) |
| **Evaluation** | 大模型证据链评估 | 读取已完成流程时间窗内的全模块证据，独立子进程流式输出合规评分与评语 | [evaluation/README.md](evaluation/README.md) |
| **Interfaces** | 接口层与双路可视化 | FastAPI HTTP / WS 转发（`interfaces/`）与 Vue 3 MSE 双路锁步前端（`frontend/`） | [interfaces/README.md](interfaces/README.md) · [frontend/README.md](frontend/README.md) |

### 五大规程状态机

![五大规程体系总览](assets/rules-lifecycle.svg)

规程引擎驻留 Web 主进程，启动时由 `RuleRegistry.discover()` 自动扫描注册（受 [config.yaml](config.yaml) 的 `rules.*` 开关控制），只消费 `EventBusMiddleware` 事件而不直接触碰音视频或模型推理。前 4 类流程起止由 `FlowEventRecorder` 统一合并写入 `rules/flow_events.json` 并驱动合规评估；`personnel_status` 持续监测离盘、无人值守与工位离岗并输出实时违规告警，扩展规范见 [rules/README.md](rules/README.md)。

### 时间轴同步与双路锁步

![时间轴隔离与前后端同步](assets/sync-and-timelines.svg)

- **三条时间轴严格隔离**：`localSec`（源视频播放秒数）控制前端画面与事件流展示门槛；`globalSec`（未结束 `expected_sources` 进度最小值）驱动推理侧全局对齐；墙钟 `now`（`time.time()`）仅用于节流、心跳与接口超时统计，绝不混用。
- **双通道与双路锁步**：WebSocket `/ws/data` 下行拆分二进制 fMP4 分片（MSE 中 `front` 为主时钟、`pop` 从动跟随，偏差超阈值硬同步）与 JSON 结构化批次/评估直推流；上行仅上报 `{ "type": "playback_progress", "current_sec": ... }`。
- **状态量 vs 事件流 & 同秒排序**：监控室人数与凝视状态量实时刷新，字幕、流程与评估报告严格跟随播放时刻展示；同秒流程通知按 `(时间 → flow_id → 开始/结束)` 稳定排序，区分「同句应答」与「被新沟通顶掉」语义。

### 块级流式语音流水线

![流式语音处理流水线](assets/voice-pipeline.svg)

- **内存 O(1) 有界**：按绝对秒固定窗口环形缓冲，与音频总时长解耦，同一采集实现兼容本地视频文件与实时流。
- **保护词与句内词序**：岗位词与核心口令自动派生为保护词（防被句边界切开）；转写结果严格按关键词在句中的实际出现位置排序输出，确保 `NormalCommRule` 等状态机信号时序不变。

---

## 快速开始

### 1. 环境要求与容量规划

| 维度 | 标准双卡生产配置 | 单卡降级调试配置 | 说明 |
|---|---|---|---|
| **Python 运行时** | `3.10` | `3.10` | 与 CI 及生产环境保持一致（[.python-version](.python-version)） |
| **GPU 与显存** | 双卡 CUDA（合计 ≥ 30GB） | 单卡 ≥ 24GB（或关闭部分模块） | `tracker` ~4GB（GPU 0）；`behavior` ~4GB + `voice` ~4GB + `evaluation` ~16GB（GPU 1） |
| **Redis** | `6.x+`（**每实例独立 db**） | `6.x+`（独立 db） | 必须支持 Stream 与 Hash；`/start` 与 `/reset` 会执行 `flushdb()` |
| **系统工具** | `ffmpeg`（PATH 可执行） | `ffmpeg` | fMP4 转封装与 PCM 增量音频管道必需 |
| **Node.js** | `20.x`（仅构建阶段） | `20.x`（仅构建阶段） | 生产运行阶段不依赖 Node 进程，后端直接静态托管 `frontend/dist/` |
| **磁盘预留** | 模型权重约 20–30GB + 结果目录 | 同左 | 每次运行按 `run_id` 写入独立结果目录与 `run.log`，建议定期归档清理 |

### 2. 安装依赖与构建前端

```bash
git clone https://github.com/SenpeWang/Hedian.git
cd Hedian

conda create -n hedian python=3.10 -y
conda activate hedian
pip install -r requirements.txt

cd frontend
npm ci
npm run build
cd ..
```

> [!NOTE]
> `frontend/dist/` 不入版本库；生产服务启动前必须在 `frontend/` 执行 `npm run build`，后端 `FastAPI` 会以 `NoCacheStaticFiles` 自动静态托管。

### 3. 准备模型权重与输入数据

> [!NOTE]
> 模型权重与示例音视频不随代码仓库分发，请按相对路径准备（或通过软链接挂载到 `models/` 与 `data/`）。生产运维通过 `--config config.prod.yaml`（外部独立配置副本）覆盖本机权重路径；开发阶段严禁擅自改动受控 [config.yaml](config.yaml) 中的模型路径与标定阈值。

| 数据与标定路径 | 说明 |
|---|---|
| `data/videos/camFRONT.mpg`（或 `.mp4`） | 正面全局视角视频（含音轨，供 `Tracker` 与 `Voice` 使用） |
| `data/videos/camPOP.mpg`（或 `.mp4`） | 操作盘近景视角视频（供 `Behavior` 使用） |
| `data/workstations.json` | 机室工位基准点与判定多边形（已入库，支持 [tools/calibrate_anchors.py](tools/calibrate_anchors.py) 标定） |
| `data/ROI.json` / `data/ROI_room{id}.json` | 关键区域标注，供视线关注度判定 |
| `data/results/` | 运行产物根目录（按 `<run_id>` 自动创建，需可写权限） |

<details>
<summary>展开查看完整模型权重清单（11 项 → <code>models/</code>）</summary>

| 模型名称 | 用途与配置项 | 推荐路径 |
|---|---|---|
| `best_nuclear.pt` | 人员检测（`tracker.detection.weights` / `identity.detection.weights`） | `models/detection/best_nuclear.pt` |
| `pose.pt` | 姿态估计（`tracker.detection.pose_model`） | `models/detection/pose.pt` |
| `detect_4class.pt` | 操作台行为四分类（`behavior.detection.weights`） | `models/behavior/detect_4class.pt` |
| `pose.pt` | 手部角色判别姿态（`behavior.detection.pose_model`） | `models/behavior/pose.pt` |
| `detect_3class_union.pt` | 可选并集召回补框（`behavior.detection.union_weights`） | `models/behavior/detect_3class_union.pt` |
| `yolov8n_head.onnx` | 头部检测（`gaze.head_model`） | `models/gaze/yolov8n_head.onnx` |
| `gazelle_dinov3_vits16plus_finetuned_1x3x640x640_1xNx4.onnx` | 视线估计（`gaze.gaze_model`） | `models/gaze/gazelle_dinov3_vits16plus_finetuned_1x3x640x640_1xNx4.onnx` |
| `buffalo_l` | 人脸识别模型（`identity.face.model_name`） | InsightFace 缓存或 `models/identity/` |
| `Qwen3-ASR-0.6B-finetuned-v570e` | 语音转录微调权重（`voice.model_path`） | `models/voice/...`（或本地权重目录） |
| `Qwen3-ForcedAligner-0.6B` | 字词级强制对齐（`voice.aligner_path`） | `models/voice/qwen/Qwen3-ForcedAligner-0.6B` |
| `Qwen3-8B` | 合规评估大模型（`evaluation.model_path`） | `models/evaluation/Qwen3-8B` |

</details>

### 4. 启动服务与冒烟验证

```bash
python3 main.py --config config.yaml --gpu 0 --port 5002 --redis-db 0
```

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--config` | 根目录 `config.yaml` | 指定环境专用配置文件路径（生产推荐挂载独立配置） |
| `--gpu` | `"0"` | 覆盖默认 GPU 回退卡号（单卡环境同步将 `app.gpu_map` 中的 `"1"` 改为 `"0"`） |
| `--port` | `config.app.port`（`5002`） | 覆盖 HTTP / WebSocket 服务监听端口 |
| `--redis-db` | `config.redis.db`（`0`） | 覆盖 Redis 逻辑库编号（多实例隔离必填） |

```bash
curl http://127.0.0.1:5002/status
curl http://127.0.0.1:5002/api/modules
curl -X POST http://127.0.0.1:5002/start
curl -X POST http://127.0.0.1:5002/stop
curl -X POST http://127.0.0.1:5002/reset
```

---

## 生产部署与安全基线

### 后台常驻与多实例隔离

```bash
setsid nohup python3 main.py --config config.prod.yaml --port 5002 --redis-db 0 > /var/log/hedian-5002.log 2>&1 < /dev/null &
```

- **同机多实例强隔离**：因 `POST /start` 与 `POST /reset` 会对当前 Redis 数据库执行 `flushdb()`，同机部署多个实例时**必须为每个实例分配独立的 `--port`、独立的 `--redis-db` 以及独立的 `paths.result_root`**，严禁共享同一 Redis `db`。

### 安全边界与反代要求

> [!CAUTION]
> **当前应用层未内置用户认证、鉴权（Token / Session）、CORS 控制或 HTTPS / WSS 加密。** 设计前提是运行于受控工业内网或前置反向代理之后，**严禁将 `5002` 端口直接暴露至公网**。

1. **网络隔离与反向代理**：通过防火墙限制仅内网或反向代理（Nginx / Envoy）可访问后端端口；跨网段访问时必须在代理层强制启用 **TLS（HTTPS / WSS）** 与统一鉴权（如 SSO / Basic Auth / IP 白名单）。
2. **WebSocket 代理配置**：反向代理需显式透传 `Upgrade` / `Connection` 请求头，并将长连接读写超时调高（建议 ≥ 300s），防止大模型流式评估期间断连。
3. **Redis 隔离**：使用专用 Redis 实例或密码认证，禁止与核心生产业务共用 Redis 库。

### 运维、日志与可观测性

- **运行日志与产物结构**：每次运行在 `{paths.result_root}/{run_id}/` 下生成统一日志 `run.log`（主进程与各推理子进程均通过 `redirect_file_logger` 汇聚）及模块产物目录（`voice/`、`tracker/`、`gaze/`、`behavior/`、`identity/`、`rules/`、`evaluation/`、`qwen/`）。
- **子进程防孤儿与显存回收**：`main.py` 拉起的感知子进程内嵌父进程 PID 存活巡检线程，父进程异常退出后子进程自动退出释放 GPU 显存；大模型评估子进程在单次流程评估完结后立即退出释放约 16GB 显存。
- **健康探活与指标观测**：通过 `GET /status` 探活流水线状态（`idle` / `running`）与在线 WebSocket 客户端数；前端在 `window.__playbackMetrics` 暴露 MSE 缓冲与同步指标用于排障。

### 故障排查

<details>
<summary>展开查看高频故障排查速查（9 项）</summary>

| 现象 | 排查方向与处理 |
|---|---|
| 启动即报模型路径不存在 | 核对 [config.yaml](config.yaml) 中 `voice.model_path` / `aligner_path` 与实际目录名是否一致 |
| `/api/video/front` 返回 404 | `data/videos/` 下缺少硬编码文件名 `camFRONT.mp4` 或 `camFRONT.mpg`（`pop` 同理） |
| 显存溢出（OOM）/ 子进程被杀 | 单卡环境将 `app.gpu_map` 中 `"1"` 改为 `"0"`，或关闭 `modules.*` 中高耗模块；双卡需为 GPU 1 预留约 16GB 给 `evaluation` |
| 岗位词被句边界切开 | 确认 `voice.sentence_gap_sec ≥ vad_min_silence_sec`；`protected_words` 保持 `null`（自动派生） |
| 「收到」被切分为两段 | 确认 `voice.segmenter: silence_vad` 且 `vad_split_search_sec` 生效 |
| 普通沟通频繁 50s 超时结束 | 属超时兜底行为；若「请讲」无法开启新流程，核对 `rules.normal_comm: true` |
| 页面刷新后进度丢失 | 检查 Redis 连通性与多实例 `--redis-db` 是否发生跨实例 `flushdb` 误清 |
| 同秒「普通沟通开始」排在「结束」前 | 前端 `frontend/dist/` 产物过旧；重新 `npm run build` 并强制刷新浏览器 |
| 指向或告警阈值过密 / 过疏 | 按现场机位与镜头焦距调整 `supervision.*`、`gaze.*` 或 `behavior.finger_screen.*` / `finger_file.*` |

</details>

---

## 配置与接口总览

### 配置索引

全部运行参数以 [config.yaml](config.yaml) 为**唯一配置源**（各子模块细粒度阈值说明见对应 `<dir>/README.md`）：

| 顶层配置段 | 核心参数与默认值摘要 | 负责范围与详细说明 |
|---|---|---|
| `app` | `port=5002` · `fps=30.0` · `gpu_default="0"` · `gpu_map`（tracker/identity=`0`，其余=`1`） | 全局端口、帧率与 GPU 进程分配 |
| `redis` | `host=localhost` · `port=6379` · `db=0` | 专用 Redis 连接参数 |
| `paths` | `data_root=data` · `model_root=models` · `result_root=data/results` | 数据、模型权重与结果根目录 |
| `videos` | `front=data/videos/camFRONT.mpg` · `pop=data/videos/camPOP.mpg` | 两路推理输入视频源路径 |
| `scene` | `room_id=1` · `workstations=data/workstations.json` · `roi=""` | 机室工位多边形与 `ROI` 配置 |
| `supervision` | `bind_hold_sec=10.0` · `unbind_hold_sec=10.0` · `dist_close_px=200` · `dist_near_px=560` 等 | 监护制距离/绑定阈值与举手防抖 |
| `tracker` | `detection.conf_threshold=0.65` · `pose_confidence=0.35` · `nms_threshold=0.35` · `weights` | [perception/tracker/README.md](perception/tracker/README.md) |
| `gaze` | `head_conf_th=0.55` · `inout_th=0.5` · `heatmap_th=0.3` · `head_model` / `gaze_model` | [perception/gaze/README.md](perception/gaze/README.md) |
| `identity` | `embedded=true` · `away_hold_sec=2.0` · `face.model_name=buffalo_l` · `lock.*` | [perception/identity/README.md](perception/identity/README.md) |
| `behavior` | `detection.*`（`frame_step=8` / 四分类置信度）· `finger_screen.*` · `finger_file.*` | [perception/behavior/README.md](perception/behavior/README.md) |
| `voice` | `sample_rate=16000` · `segmenter=silence_vad` · `sentence_gap_sec=1.0` ≥ `vad_min_silence_sec=0.8` · `protected_*` | [perception/voice/README.md](perception/voice/README.md) |
| `evaluation` | `model_path=models/evaluation/Qwen3-8B` | [evaluation/README.md](evaluation/README.md) |
| `modules` | `gaze` / `voice` / `tracker` / `identity` / `personnel_status` / `info_notice` / `behavior` / `evaluation` | 感知与流水线模块启停总开关 |
| `rules` | `supervision` / `self_ticket` / `personnel_status` / `info_notice` / `normal_comm` 及 `params.personnel_status` | [rules/README.md](rules/README.md) |

### HTTP / WebSocket 接口速查

> 完整请求体、响应示例、WebSocket 二进制帧格式、Redis 键、`EventTopic` 与前端 TypeScript 类型定义以 [API.md](API.md) 为**唯一权威源**。

| 方法 | 路径 | 职责 | 幂等 / 关键副作用 |
|---|---|---|---|
| `POST` | `/start` | 启动推理流水线 | 幂等；启动前执行 `flushdb()` 清整库 |
| `POST` | `/stop` | 停止推理子进程 | 幂等；删 `inference:*`/`module:*`/`pipeline:*` 并发 WS `done` |
| `POST` | `/reset` | 复位服务与缓存 | 幂等；终止进程 + `flushdb()` + 清空可视化缓存（无 WS 通知） |
| `GET` | `/status` | 探活与连接查询 | 返回 `{pipeline, ws_clients}` |
| `GET` | `/api/config` | 读取生效配置 | 返回合并兜底值后的完整配置 |
| `GET` | `/api/modules` | 读取模块开关 | 返回 `modules` 开关字典 |
| `GET` | `/api/video/front` | 正面视角源视频流 | 支持 HTTP Range 206（按 `data/videos/camFRONT.{mp4,mpg}` 解析） |
| `GET` | `/api/video/pop` | 操作盘视角源视频流 | 支持 HTTP Range 206（按 `data/videos/camPOP.{mp4,mpg}` 解析） |
| `WS` | `/ws/data` | 实时双工数据通道 | 建连补发快照；下行 fMP4 二进制 + JSON 批推/报告；上行播放进度 |

---

## 项目结构与文档导航

### 根目录权威文档地图

| 文档 | 权威范围 | 适用读者 |
|---|---|---|
| [README.md](README.md)（本文档） | 系统定位、宏观架构、容量规划、生产部署、安全运维与工程总览 | 架构师 · 运维部署 · 贡献者 |
| [API.md](API.md) | HTTP 路由、WebSocket 协议、Redis 键、`EventTopic` 事件总线与前后端字段契约 | 前后端研发 · 模块研发 · 联调测试 |
| [AGENTS.md](AGENTS.md) | L0 全局协作总控入口与按需加载导航（配合各目录 `<dir>/AGENTS.md` 渐进式披露） | AI 编码助手 · 代码审查 |
| [CLAUDE.md](CLAUDE.md) | 指向 [AGENTS.md](AGENTS.md) 的软链接（修改 `AGENTS.md` 自动同步生效） | Claude Code / 终端协作 |
| [命名规范.md](命名规范.md) | 核心概念权威词典、禁用清单、缩写白名单与安全改名规程 | 研发团队 · Code Review |
| [assets/README.md](assets/README.md) | 架构/流程 SVG 图示维护清单、源码同步对照与无小字规范 | 文档维护 · 架构演进 |

```text
├── .github/                # CI 工作流（lint.yml / commitlint.yml）与 PR 模板
├── main.py                 # 极简 CLI 启动入口（委托 orchestrator.run_cli）
├── config.yaml             # 运行参数唯一事实源
├── requirements.txt        # Python 运行依赖
├── .python-version         # uv 锁定的 Python 运行版本（3.10）
├── .importlinter           # import-linter 跨层依赖与重依赖隔离契约
├── pyproject.toml          # uv 开发依赖与 Ruff（E/W/F/I/UP/B + format, 120, py310）/ ty 配置
├── uv.lock                 # uv 锁定的开发与门禁工具链依赖
├── commitlint.config.mjs   # Conventional Commits 提交格式校验规则
├── API.md                  # 接口与事件协议权威文档
├── AGENTS.md               # L0 全局 AI 协作总控入口（按需加载各目录 <dir>/AGENTS.md）
├── CLAUDE.md               # 指向 AGENTS.md 的软链接（CLAUDE.md -> AGENTS.md）
├── 命名规范.md              # 领域命名词典与禁用清单
│
├── assets/                 # 宏观架构与流程 SVG 图示及规范
├── infra/                  # 基础设施层（配置 / 路径 / 场景 / Redis 连接 / 原子存储 / 日志 / 几何）
├── runtime/                # 运行时中间件层（EventBusMiddleware / InferenceStreamMiddleware / InferenceSyncMiddleware / VisEncoderMiddleware）
├── perception/             # 多模态感知层（tracker / gaze / identity / behavior / voice + 共享域类型 types）
├── rules/                  # 合规规程领域层（五大规程状态机 + FlowEventRecorder）
├── evaluation/             # 流程评估层（独立 GPU 子进程：证据链提取 + Qwen3-8B 合规评估）
├── orchestrator/           # 应用编排层（CUDA 环境引导 / 子进程生命周期 / Redis 清库 / 服务装配）
├── interfaces/             # 接口层（FastAPI HTTP 路由 / WebSocket 推送 / 视觉流转发）
├── frontend/               # Vue 3 + TypeScript + Vite 前端界面与 MSE 播放内核
├── tools/                  # 工位标定脚本与静态门禁工具（禁注释 / 文档一致性）
├── tests/                  # 离线纯逻辑 stdlib unittest 单元测试与 integration/ 集成测试套件
├── models/                 # 模型权重目录（自备，不入库）
└── data/                   # 输入视频与输出目录（除 workstations.json 外不入库）
```

### 受管目录文档与域级规范索引

所有受管目录均配备独立 `README.md`（由 `tools/check_docs.py` 在 CI 强制与源码树同步），核心域另配按需加载的 `AGENTS.md`（L1）：

| 目录 | 职责说明 | 目录文档 | 域级规范（L1） |
|---|---|---|---|
| `assets/` | 面向 GitHub 的宏观架构 / 规程 / 同步 / 语音 SVG 图示与规范 | [assets/README.md](assets/README.md) | — |
| `infra/` | 配置、路径、机室场景、原子存储、Redis 连接池、日志与纯标准库几何 | [infra/README.md](infra/README.md) | [infra/AGENTS.md](infra/AGENTS.md) |
| `runtime/` | 跨进程事件总线、推理流写入、多源时钟对齐与 fMP4 编码推流中间件 | [runtime/README.md](runtime/README.md) | [runtime/AGENTS.md](runtime/AGENTS.md) |
| `perception/` | 多模态感知层总览、`BaseModule` 模板、共享 `STrack` 类型与拓扑 | [perception/README.md](perception/README.md) | [perception/AGENTS.md](perception/AGENTS.md) |
| `perception/tracker/` | 正面视角多目标跟踪、距离人数监控与内嵌模块编排 | [perception/tracker/README.md](perception/tracker/README.md) | 见 `perception/AGENTS.md` |
| `perception/gaze/` | 头部检测、视线估计、ROI 分类与离盘关注度判定 | [perception/gaze/README.md](perception/gaze/README.md) | 见 `perception/AGENTS.md` |
| `perception/identity/` | 人脸身份锁定与工位在岗 / 离岗防抖状态机 | [perception/identity/README.md](perception/identity/README.md) | 见 `perception/AGENTS.md` |
| `perception/behavior/` | 正面举手检测与操作盘指屏 / 指文件识别 | [perception/behavior/README.md](perception/behavior/README.md) | 见 `perception/AGENTS.md` |
| `perception/voice/` | 流式音频采集、在线切片、ASR 转录与跨段保护词成句 | [perception/voice/README.md](perception/voice/README.md) | 见 `perception/AGENTS.md` |
| `rules/` | 五大规程状态机实现、注册发现与流程事件落盘 | [rules/README.md](rules/README.md) | [rules/AGENTS.md](rules/AGENTS.md) |
| `evaluation/` | 流程多模态数据提取与 Qwen3-8B 大模型合规评估 | [evaluation/README.md](evaluation/README.md) | [evaluation/AGENTS.md](evaluation/AGENTS.md) |
| `orchestrator/` | 应用编排、CUDA 环境引导、推理子进程生命周期管理与装配 | [orchestrator/README.md](orchestrator/README.md) | [orchestrator/AGENTS.md](orchestrator/AGENTS.md) |
| `interfaces/` | FastAPI 路由、WebSocket 推送、视觉流转发与静态托管 | [interfaces/README.md](interfaces/README.md) | [interfaces/AGENTS.md](interfaces/AGENTS.md) |
| `frontend/` | Vue 3 + TypeScript + Vite 前端工程与 MSE 双路锁步内核 | [frontend/README.md](frontend/README.md) | [frontend/AGENTS.md](frontend/AGENTS.md) |
| `tools/` | 工位基准标定、全仓禁注释与文档/SVG 一致性检查工具 | [tools/README.md](tools/README.md) | [tools/AGENTS.md](tools/AGENTS.md) |
| `tests/` | 标准库 `unittest` 离线单元测试套件与分层规范 | [tests/README.md](tests/README.md) | [tests/AGENTS.md](tests/AGENTS.md) |
| `tests/integration/` | 跨模块离线端到端逻辑集成测试套件（语音/同步/身份/行为） | [tests/integration/README.md](tests/integration/README.md) | 见 `tests/AGENTS.md` |

---

## 开发与贡献指南

### 分支保护与 PR 流程

1. **`main` 分支受平台级强制保护**（含管理员同样生效）：禁止直推 `main`、禁止强推与删除，所有变更必须从最新 `main` 拉出独立功能分支后提交 Pull Request。
2. **PR 模板与提交规范**：按 [PR 模板](.github/PULL_REQUEST_TEMPLATE.md) 填写变更范围、保护区核对与验证结果；提交信息遵循 [commitlint.config.mjs](commitlint.config.mjs) 的 Conventional Commits `<type>(<scope>): <subject>`（简体中文祈使句、不加句号）。
3. **5 项必选 CI 检查**：须同步最新 `main` 并确保全部 5 项必选状态检查通过后方可合并。

### CI 质量门禁矩阵

| 工作流 | 必选检查（Job） | 校验内容 |
|---|---|---|
| [lint.yml](.github/workflows/lint.yml) | **Python 语法与规范** | `compileall` · `check_no_comments.py` · `check_docs.py`（含零豁免 `--pr-diff --strict` 阻断、`EventTopic`/路由/Redis/路径与 SVG 检查）· `ruff check .` · `ruff format --check .` · `ty check` · `lint-imports` |
| [lint.yml](.github/workflows/lint.yml) | **单元测试** | `uv run --no-sync python -m unittest discover -s tests -v` |
| [lint.yml](.github/workflows/lint.yml) | **集成测试** | `uv run --no-sync python -m unittest discover -s tests/integration -v` |
| [lint.yml](.github/workflows/lint.yml) | **前端规范与构建** | `npm ci` · `npm run lint` · `npm run format:check` · `npm run build`（`vue-tsc -b && vite build`） |
| [commitlint.yml](.github/workflows/commitlint.yml) | **commitlint** | 校验 PR/Push 区间内全部提交是否符合 Conventional Commits 规范 |

### 本地开发环境与一键校验

```bash
uv sync --frozen --only-group dev
uv run --no-sync python tools/check_no_comments.py
uv run --no-sync python tools/check_docs.py
uv run --no-sync python tools/check_docs.py --working-tree --strict
uv run --no-sync python -m compileall -q main.py infra runtime perception rules evaluation interfaces orchestrator tools tests
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync ty check
uv run --no-sync lint-imports
uv run --no-sync python -m unittest discover -s tests -v
uv run --no-sync python -m unittest discover -s tests/integration -v
```

前端变更时，在 `frontend/` 下执行：

```bash
cd frontend && npm ci && npm run lint && npm run format:check && npm run build
```

### 协作与编码约定

- **分层渐进式规范**：[AGENTS.md](AGENTS.md)（[CLAUDE.md](CLAUDE.md) 软链接指向该文件）为 L0 全局入口，各核心目录配 `<dir>/AGENTS.md`（L1）按需加载。
- **工程与命名原则**：遵循 TDD 优先、强类型设计、逻辑段间留空行、零普通注释红线及 [命名规范.md](命名规范.md)（Python 禁止 `data`、`info`、`result`、`tmp` 等泛化命名）。
- **保护区与版本库卫生**：未经明确指令不得修改既有模型路径、评估 Prompt 与标定阈值；切勿提交 `frontend/dist/`、`frontend/node_modules/`、本机绝对路径、模型权重、视频或运行日志。

---

## 许可证

未经课题组许可不得外传。
