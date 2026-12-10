# 核电站监护制合规检测系统

> 核电站主控室场景下的多模态合规性实时检测系统：分析 front（正面）与 pop（操作盘）两路音视频，判定操作人 / 监护人是否按规程执行监护制、自唱票与信息通报等既定流程，检测结果由大模型对完整流程的多模态证据链进行合规评估，前端流式可视化呈现。
>
> 系统内建：监护制 / 自唱票 / 信息通报 / 人员状态 / **普通沟通** 五类规程状态机；语音转写采用**流式流水线**（增量读音频 + 在线 VAD 切片 + 跨段成句 + 保护词）；对话关键词标红、同句应答、"被新沟通顶掉"语义、前端流程通知同秒稳定排序。版本变更记录见 [Releases](https://github.com/SenpeWang/Hedian/releases)。

| 后端 | Python 3.10 · FastAPI · Redis Stream+Hash · ffmpeg fMP4 |
|------|------|
| 前端 | Vue 3 · TypeScript · Vite · ESLint + Prettier · MSE 流式播放 |
| 感知 | YOLO11 检测 · YOLO26s 姿态 · OC-SORT 跟踪 · MediaPipe 指向手势 · Qwen3-ASR 流式语音对齐 · Qwen3-8B 评估 |
| 代码规模 | 80 个 Python 文件 / 约 19,900 行 · 27 个前端源文件 / 约 2,600 行 |

---

## 目录

- [系统架构](#系统架构)
- [核心能力](#核心能力)
- [环境要求](#环境要求)
- [准备资源](#准备资源)
- [部署指南](#部署指南)
- [配置参考](#配置参考)
- [接口参考](#接口参考)
- [推送与交互逻辑](#推送与交互逻辑)
- [语音流式流水线](#语音流式流水线)
- [项目结构](#项目结构)
- [故障排查](#故障排查)
- [开发说明](#开发说明)
- [贡献指南](#贡献指南)
- [许可证](#许可证)

---

## 系统架构

```mermaid
flowchart LR
    classDef src   fill:#e3f2fd,stroke:#1976d2,color:#0d47a1
    classDef pipe  fill:#fff3e0,stroke:#f57c00,color:#e65100
    classDef core  fill:#e8f5e9,stroke:#388e3c,color:#1b5e20
    classDef rule  fill:#fce4ec,stroke:#c2185b,color:#880e4f
    classDef eval  fill:#f3e5f5,stroke:#7b1fa2,color:#4a148c
    classDef web   fill:#e0f7fa,stroke:#0097a7,color:#006064
    classDef fe    fill:#fff8e1,stroke:#fbc02d,color:#ff6f00

    subgraph SRC["数据源"]
        F["camFRONT.mpg + 音频"]:::src
        P["camPOP.mpg"]:::src
    end
    subgraph PIPE["感知层"]
        TR["Tracker<br/>检测·姿态·MOT"]:::pipe
        GZ["Gaze<br/>头部·视线"]:::pipe
        VO["Voice<br/>流式ASR·对齐"]:::pipe
        BH["Behavior<br/>举手·指屏·指文件"]:::pipe
    end
    subgraph BUS["核心层"]
        EB["事件总线<br/>Redis Stream"]:::core
        SYNC["同步对齐器"]:::core
        VIS["可视化编码<br/>fMP4"]:::core
    end
    subgraph RULE["规程状态机"]
        R1["监护制"]:::rule
        R2["自唱票"]:::rule
        R3["信息通报"]:::rule
        R4["人员状态"]:::rule
        R5["普通沟通"]:::rule
    end
    subgraph EVAL["评估层"]
        LL["Qwen3-8B<br/>合规评估"]:::eval
    end
    subgraph WEB["服务层"]
        HTTP["FastAPI HTTP"]:::web
        WS["WebSocket /ws/data"]:::web
    end
    FE["展现层<br/>Vue3 + MSE"]:::fe

    F --> TR & GZ & VO
    P --> BH
    TR & GZ & VO & BH --> EB
    EB --> SYNC & RULE
    RULE --> EVAL --> VIS
    VIS --> WS & HTTP --> FE
```

**关键设计点**

- **事件总线解耦**：各推理模块只向总线发布事件，规程状态机被动消费，模块可独立增删；规则由 `RuleRegistry.discover()` 扫描 `rules/` 目录自动发现注册。
- **视角级 GPU 分配**：`config.yaml` 按模块指定 GPU；默认 `tracker` 独占 GPU 0，`voice` / `behavior` / `evaluation`（约 16GB）共用 GPU 1（单卡环境请将 `gpu_map` 中非 0 值全部改为 `"0"` 并关闭高耗模块）。
- **语音块级流式**：ffmpeg 管道增量读音频 → 在线 VAD 切片 → 逐段解码即出 → 跨段全局词流成句，**保留字级时间戳**（下游对齐/判定/渲染全部依赖时间戳）。
- **推理解耦常驻**：`main.py` 以子进程拉起各推理流，Web 服务常驻；进程异常不影响 HTTP 面。
- **状态可回放**：Redis 记录推理与模块状态，WebSocket 连接时补发状态快照，前端刷新即恢复进度。

---

## 核心能力

| 模块 | 能力 | 说明 |
|------|------|------|
| Tracker | 人员追踪 | 目标检测 + 姿态估计 + 多目标跟踪，输出操作人 / 监护人身份 |
| Gaze | 眼睛关注度 | 头部姿态 + 视线估计，判定是否注视关键区域 |
| Voice | 语音转录 | **流式流水线**：增量读音频 + 在线切片 + 跨段成句 + 字词级时间对齐 + 行业术语归一化，支撑唱票比对 |
| Behavior | 行为检测 | 举手、手指屏幕、指向文件三类关键动作；指向判定采用 YOLO 四分类 + MediaPipe 21 关键点手势规则，并在事件时刻判别人手角色（机组长 / 操作员） |
| Rules | 规程判定 | 监护制 / 自唱票 / 信息通报 / 人员状态 / **普通沟通** 五大状态机实时研判 + 违规告警 |
| Evaluation | 合规评估 | 大模型基于完整多模态证据链输出合规结论与打分 |
| Frontend | 流式可视化 | 视频、字幕（关键词标红）、关注度热力图、告警实时推送，断点续看，流程通知同秒稳定排序 |

---

## 环境要求

| 组件 | 要求 |
|------|------|
| Python | 3.10 |
| GPU | NVIDIA + CUDA，**需双卡**（合计显存 ~30GB；evaluation ~16GB / tracker ~4GB / behavior ~4GB / voice ~4GB） |
| Redis | 6.x+，需支持 Stream 与 Hash |
| Node | 20（仅前端构建阶段） |
| ffmpeg | 系统可用（fMP4 转封装 + 音频管道增量抽取） |

---

## 准备资源

> 以下模型权重与输入视频不包含在代码仓库内，需按表中路径自行准备；可将已下载的权重以软链接方式接入对应路径，代码即按表中相对路径读取。判定逻辑的权威来源为 `rules/` 源码；规程细则与设计文档不在仓库内，需向项目方单独获取。

### 模型权重 → `models/`

| 模型名称 | 作用 | 路径 |
|---|---|---|
| `best_nuclear.pt` | 人员检测（`tracker.detection.weights`） | `models/detection/best_nuclear.pt` |
| `pose.pt` | 姿态估计（`tracker.detection.pose_model`） | `models/detection/pose.pt` |
| `detect_4class.pt` | 行为检测主模型（`behavior.detection.weights`） | `models/behavior/detect_4class.pt` |
| `pose.pt` | 行为角色判别姿态模型（`behavior.detection.pose_model`） | `models/behavior/pose.pt` |
| `detect_3class_union.pt` | 可选并集召回模型，补手框召回 | `models/behavior/detect_3class_union.pt` |
| `yolov8n_head.onnx` | 头部检测（`gaze.head_model`） | `models/gaze/yolov8n_head.onnx` |
| `gazelle_dinov3_vits16plus_finetuned_1x3x640x640_1xNx4.onnx` | 视线估计（`gaze.gaze_model`） | `models/gaze/gazelle_dinov3_vits16plus_finetuned_1x3x640x640_1xNx4.onnx` |
| `buffalo_l` | 人脸识别模型（`identity.face.model_name`） | InsightFace 缓存或 `models/identity/` |
| `Qwen3-8B` | 合规评估主模型（`evaluation.model_path`） | `models/evaluation/Qwen3-8B` |
| `Qwen3-ASR-0.6B-finetuned-v570e` | 语音转录（微调权重 v570e，按 `voice.model_path` 配置） | `models/voice/...`（或本机权重路径） |
| `Qwen3-ForcedAligner-0.6B` | 字词级对齐（`voice.aligner_path`） | `models/voice/qwen/Qwen3-ForcedAligner-0.6B` |

- Qwen 系列为公开模型，也可从 ModelScope / HuggingFace 获取或换取其他模型。
- YOLO 系列为项目训练产物，需自行训练或使用项目方提供的权重。



### 视频与标注 → `data/`

| 路径 | 说明 |
|------|------|
| `videos/camFRONT.mpg` | 正面视角视频（含音轨，语音模块经 ffmpeg 管道直接抽取） |
| `videos/camPOP.mpg` | 操作盘视角视频 |
| `workstations.json` | 机室工位基准点与判定多边形（已随仓库入库） |
| `ROI.json` / `ROI_room{id}.json` | 关键区域标注，关注度判定依据 |
| `results/` | 推理结果输出目录（需可写，自动创建） |

样本数据为本项目自采，无法随仓库发布。替换为自有视频后须同步修改 `config.yaml` 的 `videos.*`。

### Redis 实例

建议使用**专用 Redis**：`/start` 接口会执行 `flushdb` 清空全部 key 以保证运行幂等，请勿与业务服务共用实例。

---

## 部署指南

### 1. 获取代码

```bash
git clone <your-repo-url>
cd <your-repo-dir>
```

后续命令均在仓库根目录执行。

### 2. 安装依赖

```bash
conda create -n hedian python=3.10 -y
conda activate hedian
pip install -r requirements.txt
```

### 3. 放置资源

按 [准备资源](#准备资源) 补齐 `models/` 与 `data/`，并核对 `config.yaml` 中所有路径指向真实文件。

### 4. 启动后端

```bash
python main.py --gpu 0            # 前台，便于观察日志
python main.py --config custom.yaml --gpu 0   # 指定配置
```

常驻部署：

```bash
setsid nohup python main.py --gpu 0 > hedian.log 2>&1 < /dev/null &
```

### 5. 构建前端

```bash
cd frontend
npm install
npm run build
```

构建产物**不入版本库**（`frontend/dist/` 已加入 `.gitignore`），克隆仓库后必须执行本步才能在浏览器访问页面。产物由后端以静态文件兜底方式托管，无需独立部署 Web 服务器。

### 6. 验证

```bash
curl http://127.0.0.1:5002/status      # 期望 {"pipeline":"idle", "ws_clients":0}
curl -X POST http://127.0.0.1:5002/start
curl http://127.0.0.1:5002/api/modules  # 确认各模块开关
```

浏览器访问 `http://<服务地址>:5002`。

### 停止 / 复位

```bash
curl -X POST http://127.0.0.1:5002/stop    # 终止推理子进程，切回 idle
curl -X POST http://127.0.0.1:5002/reset   # 同时清空 Redis 与可视化缓存
pkill -f main.py                            # 直接结束服务
```

---

## 配置参考

`config.yaml` 主要字段：

| 字段 | 默认 | 说明 |
|------|------|------|
| `app.port` | `5002` | Web 服务端口 |
| `app.gpu_map` | tracker/identity=0；voice / behavior / evaluation=1 | **单卡环境请将值 `"1"` 改为 `"0"`**；双卡部署时 tracker/identity 占用 GPU 0，voice / behavior 与约 16GB 的 evaluation 共置 GPU 1 |
| `app.gpu_default` | `"0"` | `gpu_map` 未覆盖模块的回退值，含 CLI `--gpu` |
| `app.fps` | `30.0` | 帧率基准 |
| `redis.host` / `port` / `db` | `localhost` / `6379` / `0` | Redis 连接 |
| `paths.data_root` | `data` | 数据根目录 |
| `paths.model_root` | `models` | 模型根目录 |
| `paths.result_root` | `data/results` | 结果输出目录 |
| `scene.*` | `room_id=1` / `workstations.json` | 机室编号、工位配置与 ROI 路径 |
| `videos.front` / `pop` | `data/videos/camFRONT.mpg` / `camPOP.mpg` | 输入视频路径（front 与 pop 可指向同一文件） |
| `voice.sentence_gap_sec` | `1.0` | 句边界停顿阈值，**必须 ≥ `vad_min_silence_sec(0.8)`**，否则岗位词会被句边界切开 |
| `voice.model_path` / `aligner_path` | 见仓库 | 语音模型路径 |
| `voice.vad_noise_db` 等五项 | `-35.0` / `0.8` / `0.2` / `0.35` / `30.0` | VAD 分段参数（对齐评估链路） |
| `voice.stream_block_sec` | `0.2` | 音频管道单次读取块时长，越小首包延迟越低 |
| `voice.segmenter` | `silence_vad` | 切片策略：`silence_vad`（在线 VAD）\| `fixed_window`（固定窗+重叠） |
| `voice.boundary_overlap_sec` | `0.4` | 段间左上下文重叠；重叠区重复解码，由全局词流按时间戳去重 |
| `voice.vad_split_search_sec` / `vad_split_margin_db` | `1.0` / `6.0` | 超长强制切分时在回看窗口内挑能量最低点切分（词边界保护） |
| `voice.max_sentence_sec` | `30.0` | 跨段句子组装上限，超长强制封句 |
| `voice.protected_words` | `null` | 保护词（不可被句边界切开）：`null`=自动从关键词表派生 / `[]`=关闭 / 列表=自定义 |
| `voice.protected_hold_sec` | `2.0` | 句尾为保护词未完成前缀时的最大挂起秒数 |
| `voice.fixed_window_sec` / `fixed_window_overlap_sec` | `20.0` / `5.0` | 仅 `segmenter=fixed_window` 时生效 |
| `supervision.*` | 见仓库 | 监护制绑定的时长与距离阈值、连续帧数、告警冷却 |
| `tracker.detection.*` | 见仓库 | 检测权重（`weights` / `pose_model`）、置信度、NMS、输入尺寸 |
| `gaze.*` | 见仓库 | 头部与视线模型路径（`head_model` / `gaze_model`）、关注度置信度、热力图与头部尺寸参数 |
| `behavior.detection.*` | 见仓库 | 指向检测的模型路径、跳帧与裁剪放大、四指角度阈值、四分类置信度融合与并集召回参数 |
| `behavior.finger_screen.*` / `finger_file.*` | 见仓库 | 目标归属阈值（机箱重叠比与距离 / 文件包含比）与事件去重（合并秒数 / 角色冷却 / 宽限帧 / 防抖帧） |
| `identity.*` | `embedded: true` | 人脸识别与工位在岗/离岗防抖参数（默认内嵌于 `tracker` 进程） |
| `evaluation.model_path` | `models/evaluation/Qwen3-8B` | 合规评估大模型权重路径 |
| `modules.*` | `true` | 各感知模块开关（含 `evaluation`），未备齐资源的模块可置 `false`；关停的模块会自动从对齐 `expected_sources` 中剔除，不拖住 `done` 判定 |
| `rules.*` | `true` | 各规程状态机开关（含 `normal_comm`） |

---

## 接口参考

### HTTP

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/start` | 启动流水线。幂等：运行中重复调用返回 `already_running`；启动前 `flushdb` 清空历史 |
| POST | `/stop` | 终止推理子进程，清理 `inference:*` / `module:*` / `pipeline:*`，状态切回 idle |
| POST | `/reset` | 页面刷新场景：终止进程 + `flushdb` + 清空可视化缓存 |
| GET | `/status` | 返回 `{pipeline, ws_clients}` |
| GET | `/api/config` | 返回当前生效的完整配置 |
| GET | `/api/modules` | 返回模块开关 |
| GET | `/api/video/front` | 流式下发正面视角视频（HTTP Range 206 硬解） |
| GET | `/api/video/pop` | 流式下发操作盘视角视频 |

静态资源兜底至前端 `dist/`（需先执行部署指南第 5 步构建），并强制 `no-cache` 响应头，避免部署后取到旧产物。

### WebSocket `ws://<host>:5002/ws/data`

- **下行**：服务端推送推理事件、字幕、关注度与告警数据；连接建立时补发状态快照，刷新页面即可恢复进度。
- **上行**：客户端上报播放进度 `{ "type": "playback_progress", "current_sec": 12.5 }`，用于多端同步。

---

## 推送与交互逻辑

- **消息通道**：WebSocket 下行分两类——二进制视频帧（fMP4 分片）与 JSON 结构化数据；上行仅播放进度。
- **系统通知**：推送四类流程的开始/结束事件，以及监控室人数、凝视状态量。
- **流程类型**：监护制、自唱票、信息通报、**普通沟通**四种（外加人员状态研判）。
- **评价报告**：流程结束后触发后台异步评估，待前端播放到流程结束时刻才流式推送评分与评语。
- **实时字幕**：按秒归并，仅显示已播时刻的条目，命中关键词高亮（标红）。
- **流程通知同秒排序**：前端按 `(时间 → flow_id → 开始/结束)` 稳定排序——"被顶掉"（不同 `flow_id`）时"结束"先于"开始"，"同句应答"（同 `flow_id`）时"开始"先于"结束"。
- **双路视频**：front 为主时钟、pop 从动跟随，偏差超阈值时硬同步。
- **刷新恢复**：连接建立即补发状态快照，刷新页面不丢进度。

---

## 语音流式流水线

语音转写为**块级流式**：增量读入 + 在线切片 + 逐段增量解码 + **保留字级时间戳**（下游 `key_moment` 对齐、`global_sec` 进度同步、规则判定与前端渲染全部依赖时间戳，故不采用无时间戳的 token 级流式）。

处理链路：

```
ffmpeg 管道增量读 PCM ──► 在线切片（segmenter 策略，可运行时切换）
   │                          │ silence_vad：能量 VAD，超长段在能量最低点切分（词边界保护）
   │                          │ fixed_window：固定窗 + 重叠
   ├─ 每段向前多取 boundary_overlap_sec 左上下文
   ▼
逐段解码（段闭合即回调，进度以已解码段结束时间上报）
   ▼
SentenceAssembler 跨段全局词流（重叠词按时间戳去重、保护词不被句边界切开、超长强制封句）
   ▼
process_transcribed_words（纠错/设备码/关键词，按句中出现位置输出事件）
   ▼
VOICE_KEY_MOMENT 事件（key_moment + keys） → 规程状态机
```

设计要点：

- **内存有界**：环形缓冲按绝对秒保留（约 38.6s，含切片回看窗口与左右上下文），与音频总时长无关；同一代码路径支持本地文件与 rtsp/rtmp/http 直播源。
- **保护词机制**：岗位词（一回路 / 二回路 / 机组长 / 请讲 / 请监护 等）默认自动派生为保护词，任何停顿都不会把它们从句边界切开；句尾停在保护词前缀（如"二"、"请"）时最多挂起 `protected_hold_sec` 秒等待后续。
- **关键词事件顺序**：按词在句中的实际出现位置输出（岗位词 → 请讲 → 收到），保证规则层按正确时序收到信号。
- **首包延迟**：仅需等待首个语音段闭合（约一个尾静音 0.8s），无需整文件扫描。

---

## 项目结构

```
├── main.py                 # 入口：拉起推理子进程 + Web 常驻
├── config.yaml             # 全部运行参数
├── requirements.txt        # Python 依赖
├── API.md                  # 接口文档（HTTP / WebSocket / Redis / 事件主题）
├── AGENTS.md               # AI IDE 编码与文档双层约束（浅层门禁 + 深层边界）
├── CLAUDE.md               # Claude Code 协作入口（指向 AGENTS.md）
├── 命名规范.md              # 命名规范
│
├── core/                   # 事件总线 / 推理流 / 同步对齐 / 可视化编码
├── modules/                # 感知层
│   └── voice/              #   流式语音：streaming_source / segmenters /
│                           #   sentence_assembler / speech_transcriber / voice_module
├── rules/                  # 规程状态机：监护制 / 自唱票 / 信息通报 / 人员状态 / 普通沟通
├── evaluation/             # 评估层：大模型评估 / 数据提取 / 流程管理
├── web/                    # 服务层：HTTP / WebSocket / 可视化转发
│
├── frontend/
│   ├── src/media/          # MSE 缓冲 / 播放调度 / 同步 / 保留窗口 / 指标
│   ├── src/composables/    # 字幕、播报、滚动、报表、打字机、通知等组合式逻辑
│   ├── src/components/     # 视频 / 语音 / 告警 / 报表 / 头部面板
│   └── src/api/            # 管线接口封装
│
├── models/                 # 模型权重（自备，不入库）
├── tools/                  # 标定脚本、禁注释与文档一致性检查工具
├── tests/                  # 离线纯逻辑单元测试套件
└── data/                   # 视频与结果（自备，不入库，workstations.json 除外）
```

### 各目录使用文档

| 目录 | 说明 | 文档 |
|---|---|---|
| `core/` | 事件总线、推理流同步、原子存储、fMP4 编码与几何工具 | [core/README.md](core/README.md) |
| `modules/` | 多模态感知层总览与进程拓扑 | [modules/README.md](modules/README.md) |
| `modules/tracker/` | 前置视角多目标跟踪、场景加载与调度编排 | [modules/tracker/README.md](modules/tracker/README.md) |
| `modules/gaze/` | 头部检测、视线估计、ROI 分类与关注度判定 | [modules/gaze/README.md](modules/gaze/README.md) |
| `modules/identity/` | 人脸身份锁定与工位离岗状态机 | [modules/identity/README.md](modules/identity/README.md) |
| `modules/behavior/` | 举手检测与操作台指向屏幕/文件检测 | [modules/behavior/README.md](modules/behavior/README.md) |
| `modules/voice/` | 流式语音采集、切片、ASR 转录与跨段成句 | [modules/voice/README.md](modules/voice/README.md) |
| `rules/` | 监护/自唱票/信息通报/普通沟通/人员状态规则与记录器 | [rules/README.md](rules/README.md) |
| `evaluation/` | 流程数据提取与 Qwen3 大模型合规评估 | [evaluation/README.md](evaluation/README.md) |
| `web/` | FastAPI 路由、WebSocket 推送与视觉流转发 | [web/README.md](web/README.md) |
| `frontend/` | Vue 3 + TypeScript + Vite 前端界面与 MSE 播放内核 | [frontend/README.md](frontend/README.md) |
| `tools/` | 工位基准标定、全仓禁注释与文档一致性检查工具 | [tools/README.md](tools/README.md) |
| `tests/` | 标准库 `unittest` 单元测试套件与运行说明 | [tests/README.md](tests/README.md) |

---

## 故障排查

| 现象 | 排查方向 |
|------|----------|
| 启动即报模型路径不存在 | 核对 `voice.model_path` / `aligner_path` 与实际目录名是否一致（下划线 vs 点号） |
| `/api/video/front` 返回 404 | `data/videos/` 下缺少硬编码文件名 `camFRONT.mp4` 或 `camFRONT.mpg` |
| 显存溢出 / 进程被杀 | 单卡环境：把 `gpu_map` 中的 `"1"` 改为 `"0"`，或关闭 `modules.*` 中的高耗模块（注意约 16GB 的 evaluation 与 voice / behavior 共置 GPU 1，需为整卡留足显存） |
| 岗位词（如"二回路"）在转录文本中被切开 | 确认 `sentence_gap_sec ≥ vad_min_silence_sec`；`protected_words` 保持 `null`（自动派生） |
| "收到"被切成"收 / 到" | 确认 `voice.segmenter: silence_vad` 且 `vad_split_search_sec` 生效（能量最低点切分 + 跨段成句） |
| 普通沟通频繁超时（50s）结束 | 属正常现象（句中确无"收到"）；若"请讲"无法开启新流程，核对 `rules.normal_comm: true` |
| 前端刷新后进度丢失 | Redis 连接失败；检查 `redis.*` 与实例可用性 |
| 前端一直转圈 | 后端未在运行，或端口与 `app.port` 不一致 |
| 同一秒"普通沟通开始"显示在"结束"之前 | 前端产物过旧；重新 `npm run build` 并强刷浏览器 |
| 告警阈值不符合现场 | 调整 `supervision.*`、`gaze.*` 阈值后重启 |
| 指向事件过密 / 过疏 | 判定松紧看 `behavior.finger_file.file_contain_threshold`、`behavior.finger_screen.screen_overlap_threshold`、`behavior.detection.straight_angle`、`behavior.detection.point_thumb_gap`；事件稠密度看 `finger_file.merge_sec`、`finger_file.grace_frames`、`finger_screen.debounce_frames`、`finger_screen.cooldown_sec` |
| 前端页面未更新 | 确认已重新 `npm run build`，且产物位于后端静态兜底目录 |

---

## 开发说明

- **依赖变更**：修改 `requirements.txt` 后需在干净环境验证一次完整启动。
- **配置变更**：新增运行参数须同步写入本 README 的配置参考表，避免文档与实现漂移。
- **新增模块**：在 `modules/` 下实现并发布事件，在 `config.yaml` 增加 `modules.*` 开关，本 README 的能力表同步补充。
- **新增规则**：在 `rules/` 下新建规则类并提供 `register()`，`RuleRegistry.discover()` 会自动发现；`config.yaml` 增加 `rules.*` 开关。
- **接口变更**：新增或调整 HTTP / WebSocket 契约，须同步更新上方接口参考表。
- **改动接口**（路由 / 字段名 / 消息类型 / Redis 键）须同步更新 `API.md`；
  **新增命名**须遵循 `命名规范.md`。
- **语音事件时序约定（勿随意调整）**：普通沟通规则 `_on_voice_intent` 的 ①~⑤ 步骤顺序以 `rules/normal_comm_rule.py` 为准；流式进度必须以已解码段结束时间上报，不得使用音频读取游标。

---

## 贡献指南

### 开发规范

- **代码风格**：Python **基于 PEP 8 并遵循 Google Python Style Guide**（4 空格缩进、行宽 ≤ 120 列、 snake_case 命名、类型注解完整，docstring 使用 Google 风格的 `Args` / `Returns` 段）；前端使用 ESLint + Prettier 统一风格（配置已随仓库提供：`frontend/eslint.config.js`、`frontend/.prettierrc`），提交前确认 `npm run lint` 与 `npx prettier --check 'src/**/*.{ts,vue}'` 均无告警。
- **CI 门禁**（`.github/workflows/lint.yml`）：Python 跑 `ruff check .`（规则集 `E`/`W`/`F`，`line-length = 120`、`target-version = "py310"`，配置见 `pyproject.toml`）、`compileall` 语法检查（覆盖 `main.py`、`core`、`modules`、`evaluation`、`rules`、`web`、`tools`、`tests`）、`python tools/check_no_comments.py`（禁止普通注释检查）、`python tools/check_docs.py`（文档一致性与死链检查；PR 附带 `--pr-diff` 同步提醒）以及 `python -m unittest discover -s tests -v`（单元测试）；前端跑 ESLint + `vue-tsc` 类型检查 + `vite build`。per-file-ignores：`main.py` 与 `tools/calibrate_anchors.py` 忽略 `E402`（入口脚本需先注入 `sys.path` 再导入）；`evaluation/qwen_evaluator.py` 忽略 `E501`（长中文 prompt 模板不折行）。相关 AI 协作与文档同步规则见 [AGENTS.md](AGENTS.md)。
- **组件命名**：Vue 组件使用 PascalCase（如 `VideoPanel.vue`）；组合式函数以 `use` 前缀驼峰命名（如 `usePlayback.ts`、`useNotify.ts`）；其余变量与函数统一 camelCase。
- **提交规范**：遵循 [Conventional Commits](https://www.conventionalcommits.org/)，并遵守原子提交 —— 详见下方「提交规范」一节。
- **注释规范**：仓库所有源码与配置文件**禁止出现普通注释**（`#`、`//`、非 JSDoc `/* */`、`<!-- -->`），避免注释与代码实现不一致；仅允许保留 Python docstring（关键函数补 Google 风格 `Args` / `Returns` 段）、前端导出的 TSDoc（`/** ... */`，含 `@param` / `@returns`）以及 `frontend/src/env.d.ts` 中的 `/// <reference types="vite/client" />` 编译器指令。

### 提交规范

遵循 [Conventional Commits](https://www.conventionalcommits.org/)：`<type>(<scope>): <subject>`。

- **type**（11 选 1）：`feat` 新功能 · `fix` 修缺陷 · `docs` 文档 · `style` 格式 · `refactor` 重构 · `perf` 性能 · `test` 测试 · `build` 构建 · `ci` CI · `chore` 杂项 · `revert` 回滚
- **scope**（本仓库模块）：`core` · `tracker` · `voice` · `gaze` · `behavior` · `rules` · `evaluation` · `web` · `frontend` · `config` · `docs` · `ci`
- **subject**：祈使句，不加句号，≤ 50 字

**一次提交只做一件事**：

- 判定：能用一句话说清 · 能独立 `git revert` · 提交后代码树仍可运行
- 同一功能的跨模块改动放一个 commit（如新增规程流程要同时改 `rules/`、`config.yaml`、`frontend/`，拆开会让前端因 `flowTypeMap` 缺键而报错）
- 互不相关的改动拆开（`fix(tracker): ...` 与 `fix(gaze): ...` 不合并）
- `type` 只能填一个，混装会让其余改动在日志与 CHANGELOG 中丢失

以上规则由 CI 校验：`.github/workflows/commitlint.yml` 在 Pull Request 指向 `main`、以及推送到 `main` 时运行 commitlint。`type` 取值、`scope` 必填、`subject` 非空且不以句号结尾、header 总长 100 以内为**强制项**（不通过则检查失败）；`scope` 是否取自上方词典、`subject` 是否 ≤ 50 字仅为**提示**，不阻断。

### 提交流程

```bash
# 1. Fork 项目并克隆到本地
git clone https://github.com/SenpeWang/Hedian.git

# 2. 创建功能分支
git checkout -b feature/new-feature

# 3. 提交更改
git commit -m "feat(core): 添加新功能描述"

# 4. 推送分支
git push origin feature/new-feature

# 5. 创建 Pull Request
```

提交前自查：前端改动需通过 `npx vue-tsc --noEmit` 类型检查；**不要提交构建产物 `frontend/dist/`**（已在 `.gitignore` 中），如需验证请本地 `npm run build` 后自测；不要提交本地环境文件（数据、模型、日志、本地路径配置等）。

---

## 许可证

未经课题组许可不得外传。
