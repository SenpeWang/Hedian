![核电站监护制合规检测系统](assets/banner.svg)

# 核电站监护制合规检测系统

> **30 秒看懂系统做什么**：面向核电站主控室的双路音视频多模态合规实时检测系统。系统同步采集 **front（正面全局 + 音轨）** 与 **pop（操作盘近景）** 两路输入，实时完成人员检测追踪、视线关注度、身份在岗、手指/举手行为与块级流式语音对齐，由 **五大规程状态机** 判定操作人 / 监护人是否按规程执行监护制、自唱票与信息通报，并在流程结束时调用 **Qwen3-8B** 独立子进程基于完整多模态证据链生成合规评分与流式评语，前端通过 **MSE 双路锁步播放** 实时呈现。版本变更记录见 [Releases](https://github.com/SenpeWang/Hedian/releases)。

| 维度 | 技术栈与核心组件 |
|---|---|
| **后端与总线** | Python 3.10 · FastAPI · Redis Stream + Hash（事件总线与状态快照）· ffmpeg fMP4 |
| **前端与播放** | Vue 3 · TypeScript · Vite · ESLint + Prettier · MSE 双路流式锁步播放 |
| **多模态感知** | YOLO11 检测 · YOLO26s 姿态 · OC-SORT 跟踪 · Gazelle/ONNX 视线 · InsightFace 人脸 · MediaPipe 21 点手势 · Qwen3-ASR 流式对齐 · Qwen3-8B 评估 |
| **工程与规模** | 80 个 Python 文件 / 约 20,000 行 · 27 个前端源文件 / 约 2,550 行 · 42 项离线 `unittest` 单测 · CI 双层门禁（[AGENTS.md](AGENTS.md)） |

---

## 目录

- [系统架构](#系统架构)
- [核心能力](#核心能力)
- [五大规程状态机](#五大规程状态机)
- [推送与交互逻辑](#推送与交互逻辑)
- [语音流式流水线](#语音流式流水线)
- [环境要求](#环境要求)
- [准备资源](#准备资源)
- [部署指南](#部署指南)
- [配置参考](#配置参考)
- [接口参考](#接口参考)
- [项目结构](#项目结构)
- [故障排查](#故障排查)
- [开发说明](#开发说明)
- [贡献指南](#贡献指南)
- [许可证](#许可证)

---

## 系统架构

![系统分层架构与进程 / GPU 拓扑](assets/architecture.svg)

**关键设计点**

- **事件总线与时钟解耦**：各感知子进程只向 `EventBus` 发布事件并向 `InferenceSync` 上报各自进度，Web 进程中的规程引擎被动消费；停用某模块时会自动从 `expected_sources` 中剔除，避免阻塞全局 `global_sec` 推进。
- **进程拓扑与视角级 GPU 分配**：`TrackerModule` 独占 **GPU 0**，并在同进程内直接承载 `Gaze`、`HandRaiser` 与默认内嵌的 `Identity（embedded: true）`；`BehaviorModule` 与 `VoiceModule` 运行于 **GPU 1**；单卡环境请将 `config.yaml` 中 `app.gpu_map` 的 `"1"` 全部改为 `"0"`。
- **评估子进程显存隔离与直推**：`evaluation/` 在流程结束时按需拉起独立 **GPU 1 子进程**加载 `Qwen3-8B`（约 16GB），任务退出即释放全部显存；生成结果**不经过 `VisEncoder`**，而是通过 `direct_fn` 直接流式推送到 WebSocket 前端。
- **进程隔离与状态恢复**：推理流水线全部以子进程运行，异常退出不影响 FastAPI Web 面；Redis 记录推理进度与状态快照，前端刷新或重连 `/ws/data` 即可恢复断点进度。

---

## 核心能力

| 模块 | 核心能力 | 实现与职责说明 | 详细文档 |
|---|---|---|---|
| **Tracker** | 人员追踪与调度 | 目标检测（YOLO11）+ 姿态估计（YOLO26s）+ OC-SORT 多目标跟踪，维护操作人/监护人距离与工位调度 | [modules/tracker/README.md](modules/tracker/README.md) |
| **Gaze** | 眼睛关注度 | 头部检测 + Gazelle ONNX 视线估计，判定操作员是否注视 `ROI` 关键区域并生成热力图与离盘告警（内嵌于 `Tracker`） | [modules/gaze/README.md](modules/gaze/README.md) |
| **Identity** | 身份与工位监控 | InsightFace 人脸识别锁定人员身份，结合 `workstations.json` 判定工位在岗/离岗防抖并发布 `IDENTITY_AWAY`（默认内嵌于 `Tracker`） | [modules/identity/README.md](modules/identity/README.md) |
| **Voice** | 块级流式语音 | ffmpeg 管道增量拉流 + 在线 VAD 切片 + 跨段成句 + 保护词机制 + Qwen3-ForcedAligner 字词级时间对齐与术语归一化 | [modules/voice/README.md](modules/voice/README.md) |
| **Behavior** | 行为与指向识别 | `camFRONT` 举手（`HandRaiser`）与 `camPOP` 指屏/指文件检测（YOLO 四分类 + MediaPipe 21 点 + 角色判别） | [modules/behavior/README.md](modules/behavior/README.md) |
| **Rules** | 五大规程状态机 | 实时消费 `EventBus` 事件流，完成监护制、自唱票、信息通报、普通沟通及人员状态违规的聚合判定与落盘 | [rules/README.md](rules/README.md) |
| **Evaluation** | 大模型合规评估 | 抽取已完成流程的多模态证据链，独立子进程运行 `Qwen3-8B` 流式输出评分与合规评语 | [evaluation/README.md](evaluation/README.md) |
| **Frontend** | 流式双路可视化 | MSE `front`/`pop` 双路锁步播放、关键词标红字幕、关注热力图、实时告警与同秒稳定排序的流程通知 | [frontend/README.md](frontend/README.md) |

---

## 五大规程状态机

![五大规程状态机触发与闭环逻辑](assets/rules-lifecycle.svg)

`rules/` 运行在 Web 主进程，由 `RuleRegistry.discover()` 启动时扫描目录自动发现注册（受 `config.yaml` 的 `rules.*` 开关控制），只负责消费 `EventBus` 结构化事件，不做音视频解码或模型推理；前 4 类流程的起止事件统一由 `FlowEventRecorder` 合并落盘至 `{result_dir}/rules/flow_events.json` 并驱动后续大模型评估，规则实现与扩展方式见 [rules/README.md](rules/README.md)。

---

## 推送与交互逻辑

![三条时间轴、双通道推送与前端同步机制](assets/sync-and-timelines.svg)

核心交互语义要点：

- **双通道 WebSocket（`/ws/data`）**：下行拆分为**二进制 fMP4 视频分片**（`front` 为主时钟、`pop` 从动跟随，偏差超阈值触发硬同步）与 **JSON 结构化消息**（状态量、流程/行为事件、以及评估 `direct_fn` 直推流式报告）；上行仅汇报 `{ "type": "playback_progress", "current_sec": ... }`。
- **三条时间轴严格隔离**：`localSec`（源视频播放时间）控制前端画面与事件展示门槛；`globalSec`（未结束 `expected_sources` 进度最小值）驱动推理协同；`now`（`time.time()` 墙钟）仅用于节流、心跳与超时统计。
- **状态量 vs 事件流**：监控室人数与凝视等**状态量**实时刷新；字幕、流程事件与评价报告等**时间事件流**仅在视频播至对应 `sec` 后展示，确保画面与文本严丝合缝。
- **同秒稳定排序与断点恢复**：流程通知按 `(时间 → flow_id → 开始/结束)` 稳定排序（同 `flow_id` 同句应答先开始后结束；异 `flow_id` 被新沟通顶掉先结束旧流程再开始新流程）；页面刷新重连时由后端补发 Redis 状态快照恢复进度。

---

## 语音流式流水线

![块级流式语音处理流水线](assets/voice-pipeline.svg)

语音转写采用**块级流式**架构（增量读入 + 在线切片 + 逐段增量解码 + **保留字级时间戳**），原因在于下游 `key_moment` 对齐、`global_sec` 进度同步、规则时序判定与前端渲染全部强依赖字词级时间戳，因此不采用无时间戳的纯 token 流式输出：

- **内存 O(1) 有界**：环形缓冲按绝对秒保留（约 `38.6s`，涵盖切片回看窗与左右上下文），与音视频总时长无关；同一代码路径支持本地文件与 RTSP / RTMP / HTTP 直播流。
- **保护词防切分**：岗位词与核心口令（如`一回路` / `二回路` / `机组长` / `请讲` / `请监护` / `收到`）默认由关键词表自动派生为保护词；若句尾停在保护词未完成前缀（如“二”、“请”），最多挂起 `protected_hold_sec`（默认 `2.0s`）等待后续词闭合。
- **句内词序不变量**：`process_transcribed_words()` 严格按关键词在句中的实际出现位置排序输出（例如 `岗位词 → 请讲 → 收到`），确保 `NormalCommRule` 等状态机按正确时序收到信号。
- **低首包延迟**：只需等待首个语音段闭合（约一个尾静音 `0.8s`），无需整文件扫描即可开始产出字幕与关键时刻。

---

## 环境要求

| 组件 | 最低 / 推荐要求 |
|---|---|
| **Python** | `3.10`（CI 与生产对齐版本） |
| **GPU 与显存** | NVIDIA + CUDA，**默认需双卡**（合计约 ~30GB：`evaluation` ~16GB / `tracker` ~4GB / `behavior` ~4GB / `voice` ~4GB） |
| **Redis** | `6.x+`，需支持 `Stream` 与 `Hash`（建议使用**专用实例**） |
| **Node.js** | `20.x`（仅前端构建与 lint 阶段使用，运行时不依赖 Node） |
| **ffmpeg** | 系统 PATH 可用（fMP4 转封装 + 音频流增量 PCM 管道抽取） |

---

## 准备资源

> [!NOTE]
> 模型权重与示例音视频不随代码仓库发布，请按下方路径自行准备（也可用软链接挂载到对应相对路径）。判定逻辑的权威来源为 [rules/](rules/README.md) 源码。

### 模型权重 → `models/`

| 模型名称 | 作用与对应配置项 | 存放路径 |
|---|---|---|
| `best_nuclear.pt` | 人员检测（`tracker.detection.weights`） | `models/detection/best_nuclear.pt` |
| `pose.pt` | 姿态估计（`tracker.detection.pose_model`） | `models/detection/pose.pt` |
| `detect_4class.pt` | 行为检测主模型（`behavior.detection.weights`） | `models/behavior/detect_4class.pt` |
| `pose.pt` | 行为手部角色判别姿态模型（`behavior.detection.pose_model`） | `models/behavior/pose.pt` |
| `detect_3class_union.pt` | 可选并集召回模型，补手框召回 | `models/behavior/detect_3class_union.pt` |
| `yolov8n_head.onnx` | 头部检测（`gaze.head_model`） | `models/gaze/yolov8n_head.onnx` |
| `gazelle_dinov3_vits16plus_finetuned_1x3x640x640_1xNx4.onnx` | 视线估计（`gaze.gaze_model`） | `models/gaze/gazelle_dinov3_vits16plus_finetuned_1x3x640x640_1xNx4.onnx` |
| `buffalo_l` | 人脸识别模型（`identity.face.model_name`） | InsightFace 缓存或 `models/identity/` |
| `Qwen3-8B` | 合规评估大模型（`evaluation.model_path`） | `models/evaluation/Qwen3-8B` |
| `Qwen3-ASR-0.6B-finetuned-v570e` | 语音转录微调权重（`voice.model_path`） | `models/voice/...`（或本机权重路径） |
| `Qwen3-ForcedAligner-0.6B` | 字词级强制时间对齐（`voice.aligner_path`） | `models/voice/qwen/Qwen3-ForcedAligner-0.6B` |

- Qwen 系列为公开模型，可从 ModelScope / HuggingFace 获取或按需替换同类模型。
- YOLO 系列为核电场景训练权重，需自行训练或使用项目方提供的权重。

### 视频、标定与产出 → `data/`

| 路径 | 说明 |
|---|---|
| `videos/camFRONT.mpg` | 正面视角视频（含音轨，语音模块经 ffmpeg 管道直接抽取） |
| `videos/camPOP.mpg` | 操作盘近景视角视频 |
| `workstations.json` | 机室工位基准点与判定多边形（已随仓库入库） |
| `ROI.json` / `ROI_room{id}.json` | 关键区域标注，关注度判定依据 |
| `results/` | 推理结果输出目录（需可写，自动创建） |

> [!IMPORTANT]
> 建议使用**专用 Redis 实例**：每次调用 `POST /start` 都会执行 `flushdb` 清空全部 key 以保证运行幂等，切勿与其它在线业务共用同一个 Redis 数据库。

---

## 部署指南

### 1. 获取代码

```bash
git clone https://github.com/SenpeWang/Hedian.git
cd Hedian
```

后续命令默认在仓库根目录执行。

### 2. 安装 Python 依赖

```bash
conda create -n hedian python=3.10 -y
conda activate hedian
pip install -r requirements.txt
```

### 3. 准备资源与核对配置

按 [准备资源](#准备资源) 补齐 `models/` 与 `data/`，并确认 [config.yaml](config.yaml) 中所有权重、视频路径与 `app.gpu_map` 符合本机环境。

### 4. 构建前端

```bash
cd frontend
npm install
npm run build
```

> [!NOTE]
> `frontend/dist/` 已列入 `.gitignore`，不会提交入库；克隆仓库后必须先执行一次 `npm run build`，后端 FastAPI 会自动静态托管该产物，无需额外配置 Nginx。

### 5. 启动与验证后端

```bash
python main.py --gpu 0                        # 前台运行，便于观察日志
python main.py --config custom.yaml --gpu 0   # 指定自定义配置文件
```

后台常驻部署：

```bash
setsid nohup python main.py --gpu 0 > hedian.log 2>&1 < /dev/null &
```

接口冒烟验证（浏览器访问 `http://<服务地址>:5002`）：

```bash
curl http://127.0.0.1:5002/status       # 期望返回 {"pipeline":"idle", "ws_clients":0}
curl -X POST http://127.0.0.1:5002/start
curl http://127.0.0.1:5002/api/modules  # 确认各感知与规程模块开关
```

### 6. 停止与复位

```bash
curl -X POST http://127.0.0.1:5002/stop   # 终止推理子进程，状态切回 idle
curl -X POST http://127.0.0.1:5002/reset  # 终止进程 + flushdb + 清空可视化缓存
pkill -f main.py                          # 直接结束服务进程
```

---

## 配置参考

全部运行参数以 [config.yaml](config.yaml) 为**唯一事实源**：

| 配置段 / 字段 | 默认值 | 说明 |
|---|---|---|
| `app.port` | `5002` | FastAPI Web 服务监听端口 |
| `app.gpu_map` | tracker/identity=`0`；voice/behavior/evaluation=`1` | **单卡环境请将 `"1"` 全部改为 `"0"`**；双卡部署下约 16GB 的 `evaluation` 与 `voice`/`behavior` 共置 GPU 1 |
| `app.gpu_default` | `"0"` | `gpu_map` 未覆盖模块的回退卡号（受 CLI `--gpu` 覆盖） |
| `app.fps` | `30.0` | 全局推理帧率基准 |
| `redis.host` / `port` / `db` | `localhost` / `6379` / `0` | 专用 Redis 连接参数 |
| `paths.data_root` / `model_root` / `result_root` | `data` / `models` / `data/results` | 数据、模型权重与运行结果根目录 |
| `scene.*` | `room_id=1` / `workstations.json` | 机室编号、工位多边形与 `ROI` 路径 |
| `videos.front` / `pop` | `data/videos/camFRONT.mpg` / `camPOP.mpg` | 两路输入路径（`front` 与 `pop` 可指向同一文件） |
| `voice.sentence_gap_sec` | `1.0` | 句边界停顿阈值，**必须 ≥ `vad_min_silence_sec(0.8)`**，防止岗位词被句边界切分 |
| `voice.model_path` / `aligner_path` | 见仓库配置 | 语音识别与字词强制对齐模型路径 |
| `voice.vad_noise_db` 等五项 | `-35.0` / `0.8` / `0.2` / `0.35` / `30.0` | 在线 VAD 分段参数 |
| `voice.stream_block_sec` | `0.2` | 音频管道单次读取块时长（秒），越小首包延迟越低 |
| `voice.segmenter` | `silence_vad` | 切片策略：`silence_vad`（能量 VAD）\| `fixed_window`（固定窗+重叠） |
| `voice.boundary_overlap_sec` | `0.4` | 段间左上下文重叠秒数；由全局词流按时间戳去重 |
| `voice.vad_split_search_sec` / `vad_split_margin_db` | `1.0` / `6.0` | 超长强制切分时在回看窗内挑选能量最低点切分（保护词边界） |
| `voice.max_sentence_sec` | `30.0` | 跨段成句上限，超时强制封句 |
| `voice.protected_words` / `protected_hold_sec` | `null` / `2.0` | 保护词列表（`null` 自动派生 / `[]` 关闭）与前缀最大挂起秒数 |
| `voice.fixed_window_sec` / `fixed_window_overlap_sec` | `20.0` / `5.0` | 仅当 `segmenter=fixed_window` 时生效 |
| `supervision.*` | 见仓库配置 | 监护制绑定/解绑时长与距离阈值、连续帧数、告警冷却 |
| `tracker.detection.*` | 见仓库配置 | 检测权重（`weights` / `pose_model`）、置信度、NMS 与输入尺寸 |
| `gaze.*` | 见仓库配置 | 头部与视线模型（`head_model` / `gaze_model`）、关注度阈值与热力图参数 |
| `behavior.detection.*` | 见仓库配置 | 指向检测权重、跳帧裁剪放大、四指角度阈值、置信度融合与并集召回 |
| `behavior.finger_screen.*` / `finger_file.*` | 见仓库配置 | 机箱重叠比/距离、文件包含比及合并/冷却/宽限/防抖去重参数 |
| `identity.*` | `embedded: true` | InsightFace 人脸锁定与工位在岗/离岗防抖参数（默认内嵌于 `tracker`） |
| `evaluation.model_path` | `models/evaluation/Qwen3-8B` | 合规评估大模型权重路径 |
| `modules.*` | `true` | 各感知模块与 `evaluation` 开关；关闭模块自动剔除 `expected_sources` |
| `rules.*` | `true` | 五大规程状态机开关（含 `normal_comm`） |

---

## 接口参考

> 完整协议字段、事件主题与 Redis 键定义以 [API.md](API.md) 为唯一权威源。

### HTTP 路由

| 方法 | 路径 | 说明 |
|---|---|---|
| `POST` | `/start` | 启动流水线（幂等：运行中返回 `already_running`；启动前执行 `flushdb`） |
| `POST` | `/stop` | 终止推理子进程并清理 `inference:*` / `module:*` / `pipeline:*`，切回 `idle` |
| `POST` | `/reset` | 页面刷新复位：终止进程 + `flushdb` + 清空可视化缓存 |
| `GET` | `/status` | 查询 `{pipeline, ws_clients}` |
| `GET` | `/api/config` | 返回当前生效的完整配置 |
| `GET` | `/api/modules` | 返回各模块开关状态 |
| `GET` | `/api/video/front` | 流式下发正面视角视频（支持 HTTP Range 206） |
| `GET` | `/api/video/pop` | 流式下发操作盘视角视频（支持 HTTP Range 206） |

静态资源兜底至 `frontend/dist/` 并强制设置 `no-cache` 响应头，避免前端发版后浏览器命中旧缓存。

### WebSocket `ws://<host>:5002/ws/data`

- **下行**：推送 fMP4 二进制分片、推理事件、字幕、关注度状态、告警及流式评估报告；连接建立时自动补发状态快照。
- **上行**：客户端回报 `{ "type": "playback_progress", "current_sec": 12.5 }` 用于前后端进度对齐。

---

## 项目结构

```text
├── main.py                 # 入口：拉起推理子进程 + 启动 FastAPI Web 常驻服务
├── config.yaml             # 全部运行参数（唯一配置源）
├── requirements.txt        # Python 依赖清单
├── pyproject.toml          # Ruff 规则集配置（E/W/F, line-length=120, py310）
├── commitlint.config.mjs   # Conventional Commits 校验规则
├── API.md                  # HTTP / WebSocket / Redis / EventTopic 协议契约唯一源
├── AGENTS.md               # AI IDE 编码与文档双层约束（浅层门禁 + 深层边界）
├── CLAUDE.md               # Claude Code 协作入口（指向 AGENTS.md）
├── 命名规范.md              # 领域中英文概念映射与禁用缩写唯一源
│
├── assets/                 # README 架构与流程语义 SVG 图示
├── core/                   # 事件总线 / 推理流同步 / 原子存储 / fMP4 编码 / 几何工具
├── modules/                # 多模态感知层（tracker / gaze / identity / behavior / voice）
├── rules/                  # 五大规程状态机 + FlowEventRecorder
├── evaluation/             # 独立 GPU 子进程：证据链提取 + Qwen3-8B 流式合规评估
├── web/                    # FastAPI 路由 / WebSocket 推送 / 可视化流转发
├── frontend/               # Vue 3 + TypeScript + Vite 前端界面与 MSE 播放内核
├── tools/                  # 工位标定脚本、全仓零注释检查与文档一致性门禁
├── tests/                  # 离线纯逻辑 stdlib unittest 测试套件（42 项用例）
├── models/                 # 模型权重目录（自备，不入库）
└── data/                   # 输入视频与输出目录（除 workstations.json 外不入库）
```

### 各目录使用文档

每个核心目录均配备独立 `README.md`，说明模块职责、源码清单、配置项与本地验证方式（由 `tools/check_docs.py` 在 CI 强制保证与源码树同步）：

| 目录 | 职责说明 | 目录文档 |
|---|---|---|
| `assets/` | 面向 GitHub 的架构 / 规程 / 同步 / 语音 SVG 图示与字号规范 | [assets/README.md](assets/README.md) |
| `core/` | 事件总线、推理流同步、原子存储、fMP4 编码与几何工具 | [core/README.md](core/README.md) |
| `modules/` | 多模态感知层总览与子进程 / 内嵌拓扑 | [modules/README.md](modules/README.md) |
| `modules/tracker/` | 正面视角多目标跟踪、场景加载与调度编排 | [modules/tracker/README.md](modules/tracker/README.md) |
| `modules/gaze/` | 头部检测、视线估计、ROI 分类与离盘关注度判定 | [modules/gaze/README.md](modules/gaze/README.md) |
| `modules/identity/` | 人脸身份锁定与工位离岗状态机 | [modules/identity/README.md](modules/identity/README.md) |
| `modules/behavior/` | 正面举手检测与操作盘指屏 / 指文件识别 | [modules/behavior/README.md](modules/behavior/README.md) |
| `modules/voice/` | 流式音频采集、VAD 切片、ASR 转录与跨段成句 | [modules/voice/README.md](modules/voice/README.md) |
| `rules/` | 监护制 / 自唱票 / 信息通报 / 普通沟通 / 人员状态规则与记录器 | [rules/README.md](rules/README.md) |
| `evaluation/` | 流程多模态数据提取与 Qwen3-8B 大模型合规评估 | [evaluation/README.md](evaluation/README.md) |
| `web/` | FastAPI HTTP 路由、WebSocket 推送与视觉流转发 | [web/README.md](web/README.md) |
| `frontend/` | Vue 3 + TypeScript + Vite 前端界面与 MSE 双路锁步内核 | [frontend/README.md](frontend/README.md) |
| `tools/` | 工位基准标定、全仓禁注释与文档一致性检查工具 | [tools/README.md](tools/README.md) |
| `tests/` | 标准库 `unittest` 离线单元测试套件与运行说明 | [tests/README.md](tests/README.md) |

---

## 故障排查

| 现象 | 排查方向 |
|---|---|
| 启动即报模型路径不存在 | 核对 `voice.model_path` / `aligner_path` 与实际目录名是否一致（下划线 vs 点号） |
| `/api/video/front` 返回 404 | `data/videos/` 下缺少配置或默认路径的正面视频文件（`camFRONT.mp4` / `camFRONT.mpg`） |
| 显存溢出 / 进程被杀 | 单卡环境将 `gpu_map` 中的 `"1"` 改为 `"0"`，或关闭 `modules.*` 中暂不需要的高耗模块；双卡需留意 GPU 1 上 `evaluation` 约占 16GB |
| 岗位词（如"二回路"）被句边界切开 | 确认 `voice.sentence_gap_sec ≥ vad_min_silence_sec`；`protected_words` 保持 `null`（自动派生） |
| "收到"被切成"收 / 到" | 确认 `voice.segmenter: silence_vad` 且 `vad_split_search_sec` 生效（能量最低点切分 + 跨段成句） |
| 普通沟通频繁 50s 超时结束 | 属正常超时兜底（句中确无"收到"）；若"请讲"无法开启新流程，核对 `rules.normal_comm: true` |
| 前端刷新后进度丢失 | Redis 连接失败或未持久化快照；检查 `redis.*` 配置与实例状态 |
| 前端一直转圈 | 后端未启动，或端口与 `app.port` 不一致 |
| 同秒"普通沟通开始"排在"结束"前 | 前端 `dist/` 产物过旧；重新执行 `npm run build` 并强制刷新浏览器 |
| 告警阈值或指向灵敏度不合现场 | 调整 `supervision.*`、`gaze.*` 或 `behavior.finger_screen.*` / `finger_file.*` 阈值后重启 |

---

## 开发说明

- **AI 协作、文档与 SVG 同步约束**：任何代码、脚本、配置或 SVG 图示改动都必须遵守 [AGENTS.md](AGENTS.md) 中的浅层 CI 门禁与深层架构/时间轴/单一事实源约束；涉及拓扑、规程、同步或语音流水线改动须按矩阵**同步更新对应目录 `README.md` 与 `assets/*.svg`**（SVG 聚焦宏观展示，采用 `1200` 宽画布、全图最低 `20px`、标题 `24–52px`、零 XML 注释，详见 [assets/README.md](assets/README.md)）。
- **契约与命名唯一源**：新增或调整 HTTP / WebSocket / `EventTopic` / Redis 键须同步更新 [API.md](API.md)；新增概念与变量命名须遵循 [命名规范.md](命名规范.md)。
- **模块与规则扩展**：
  - 新增感知模块：在 `modules/` 下实现并向 `EventBus` 发布事件，在 `config.yaml` 增加 `modules.*` 开关并同步目录文档；
  - 新增规程规则：在 `rules/` 下继承 `FlowRule` / `BaseRule` 并提供 `register()`，`RuleRegistry.discover()` 会自动发现注册。
- **语音时序不变量**：`NormalCommRule._on_voice_intent` 的步骤顺序与句内词序严格绑定；流式进度必须按已解码段结束时间上报，严禁使用音频读取游标。

---

## 贡献指南

### 开发规范与 CI 门禁

- **代码风格**：Python 遵循 PEP 8 与 Google Python Style Guide（4 空格缩进、行宽 ≤ 120 列、完整类型注解、Google 风格 docstring）；前端遵循 ESLint + Prettier（`frontend/eslint.config.js`、`frontend/.prettierrc`）。
- **零普通注释红线**：仓库所有源码与配置**禁止普通注释**（`#`、`//`、非 JSDoc `/* */`、`<!-- -->`），仅放行 Python docstring、前端 TSDoc（`/** ... */`）、`*.d.ts` 的 `/// <reference ... />` 与 `.sh` 首行 shebang。
- **CI 门禁（`.github/workflows/lint.yml`）**：
  - Python：`ruff check .`、`python -m compileall -q ...`、`python tools/check_no_comments.py`、`python tools/check_docs.py`（文档、相对链接、`assets/*.svg` 规范检查及 PR `--pr-diff` 同步提醒）以及 `python -m unittest discover -s tests -v`；
  - 前端：`npm run lint`、`vue-tsc -b` 与 `vite build`。
- **本地验证速查**：

```bash
python3 tools/check_no_comments.py
python3 tools/check_docs.py
python3 -m compileall -q main.py core modules evaluation rules web tools tests
python3 -m unittest discover -s tests -v
```

### 提交规范

遵循 [Conventional Commits](https://www.conventionalcommits.org/)（由 `.github/workflows/commitlint.yml` 强制校验）：`<type>(<scope>): <subject>`。

- **type**：`feat` 新功能 · `fix` 修缺陷 · `docs` 文档 · `style` 格式 · `refactor` 重构 · `perf` 性能 · `test` 测试 · `build` 构建 · `ci` CI · `chore` 杂项 · `revert` 回滚
- **scope**：`core` · `tracker` · `voice` · `gaze` · `behavior` · `identity` · `rules` · `evaluation` · `web` · `frontend` · `config` · `docs` · `ci`
- **subject**：祈使句简体中文，不加句号，建议 ≤ 50 字（header 总长 ≤ 100 字）；**一次提交只做一件事**（跨模块但属同一功能放一个 commit，无关改动拆开）。

### 提交流程

```bash
# 1. Fork 并克隆仓库
git clone https://github.com/SenpeWang/Hedian.git

# 2. 创建功能分支
git checkout -b feature/new-feature

# 3. 提交更改（遵守 Conventional Commits）
git commit -m "feat(core): 添加新功能描述"

# 4. 推送分支并创建 Pull Request
git push origin feature/new-feature
```

> 提交前请确保前端通过 `npx vue-tsc --noEmit`，且**不要提交 `frontend/dist/`、模型权重、视频或日志等本地产物**。

---

## 许可证

未经课题组许可不得外传。
