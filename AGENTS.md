# Hedian AI 编码与文档协作约束

本文件是仓库面向现代 AI 编码 IDE（Antigravity、Cursor、Codex、Claude Code、Copilot 等）的**唯一权威约束入口**。所有改动按「**浅层约束**（机械可判、CI 强拦截）」与「**深层约束**（架构边界、契约语义、行为验证）」两层执行。

---

## 总览：浅层约束 vs 深层约束

| 维度 | 约束对象 | 约束内容 | 执行载体 | 违规后果 |
|---|---|---|---|---|
| **浅层约束** | 语法、格式、静态卫生 | Python 编译与 `ruff`（`E`/`W`/`F`、120 列）；前端 ESLint / `vue-tsc` / `vite build`（本地推荐补充 Prettier） | CI `lint.yml` | **CI 拦截（exit 1）** |
| **浅层约束** | 注释卫生 | 全仓源码与配置禁止普通注释（`#`、`//`、非 JSDoc `/* */`、`<!-- -->`） | `tools/check_no_comments.py` | **CI 拦截（exit 1）** |
| **浅层约束** | 文档与 SVG 门禁 | 必备目录 `README.md`、源码与 `assets/*.svg` 清单一致、零死链、`config.yaml` 覆盖、SVG XML 与字号（≥ 20px）合规 | `tools/check_docs.py` | **CI 拦截（exit 1）** |
| **浅层约束** | 提交格式与 PR 同步提醒 | Conventional Commits 校验；PR 改动源码未改对应文档时发提示 | `commitlint.yml`、`check_docs.py --pr-diff` | **commitlint 拦截 / PR 告警** |
| **深层约束** | 架构边界与依赖方向 | 跨层依赖单向、纯逻辑与重依赖隔离、PEP 562 延迟导出、进程显存隔离 | `AGENTS.md` + 各目录 `README.md` | **Code Review 打回** |
| **深层约束** | 协议契约与时间轴不变量 | 冻结前后端字段名与 Redis 键、禁止混用三条时间轴、语音进度与关键词时序不可变 | `API.md` + `命名规范.md` | **静默断链 / 审查打回** |
| **深层约束** | 单一事实源与文档语义同步 | 参数/命名/契约/职责各自唯一定点维护，语义改动必同步对应文档 | `AGENTS.md` 同步触发矩阵 | **文档与实现漂移** |
| **深层约束** | 行为回归验证 | 改逻辑或修缺陷须覆盖离线行为单测，断言外部契约而非内部私有状态 | `tests/` + `unittest` | **CI 拦截 / 回归失守** |

---

## 一、浅层约束（机械可验证、CI 硬门禁）

1. **零普通注释红线**
   - 源码与配置文件禁止出现普通注释（`#`、`//`、非 JSDoc `/* */`、`<!-- -->`），由 [tools/check_no_comments.py](tools/check_no_comments.py) 在 CI 强制检查。
   - **唯一放行项**：Python docstring（Google 风格 `Args` / `Returns`）、前端 TSDoc（`/** ... */`）、`*.d.ts` 的 `/// <reference ... />` 指令以及 `.sh` 首行 shebang（`#!...`）。
2. **文档结构、文件清单与 SVG 规范机械同步**
   - 由 [tools/check_docs.py](tools/check_docs.py) 在 CI 强制检查，保证文档与图示永不滞后或损坏：
     - 每个受管目录（`core/`、`modules/` 及其 5 个子模块、`rules/`、`evaluation/`、`web/`、`frontend/`、`tools/`、`tests/`、`assets/`）必须存在 `README.md` 且在根 [README.md](README.md) 导航表中可直达；
     - 目录内实际源码文件（Python 目录的 `*.py`、前端 `frontend/src/` 的 `*.ts`/`*.vue`/`*.css`、`assets/*.svg`）必须在对应 `<dir>/README.md` 中列出；
     - `<dir>/README.md` 的目录树代码块（`├──` / `└──`）中不能残留已删除或不存在的文件名；
     - 根文档与各目录 `README.md` 中的所有相对 Markdown 链接不得存在死链；
     - [config.yaml](config.yaml) 的所有顶层配置段必须在文档中有说明覆盖；
     - `assets/*.svg` 必须为合法 XML、存在显式 `viewBox`、禁止 `<!-- -->` 注释与 `<foreignObject>`/`<script>`/`@import`，且所有文本有效 `font-size ≥ 20`（聚焦宏观架构，不堆砌细节，规范见 [assets/README.md](assets/README.md)）。
3. **代码质量与构建门禁**
   - Python：`python -m compileall -q main.py core modules evaluation rules web tools tests` 与 `ruff check .`（配置见 [pyproject.toml](pyproject.toml)）。
   - 前端：CI 运行 `npm run lint`、`npm run build`（`vue-tsc -b && vite build`）；提交前本地推荐同步执行 `npx prettier --check 'src/**/*.{ts,vue}'`。
4. **提交格式与 PR 同步提醒**
   - 提交信息遵循 [commitlint.config.mjs](commitlint.config.mjs)（`type(scope): subject`，`subject` 使用祈使句简体中文且不加句号）。
   - Pull Request 阶段自动运行 `python tools/check_docs.py --pr-diff <base> <head>`，当源码或契约文件变动而对应目录 `README.md` / `API.md` 未同批修改时输出非阻断提醒。

---

## 二、深层约束（架构、契约、语义与不变量）

浅层工具无法判断代码语义、模块边界与文档正文是否说真话；以下深层约束由开发者与 AI Agent 在设计、编码和 Review 阶段严格遵守。

### 2.1 层级边界与依赖方向
- **基础设施下沉，绝不反向依赖**：`core/` 只提供总线、配置、路径、原子存储、几何与编码工具，禁止导入 `modules/`、`rules/`、`evaluation/`、`web/`。
- **纯逻辑与重依赖隔离**：`core/geometry.py`、`modules/identity/station_state.py`、`rules/` 与 `tests/` 不得引入 `torch`、`cv2`、`ultralytics` 等重依赖；包级 `__init__.py`（`core/`、`modules/` 及其子包）保持 PEP 562 `__getattr__` 延迟导出。
- **感知模块接口隔离**：感知模块只通过注入的 `EventBus`、`InferenceStream` 与 `PathConfig` 通信，不直接写 Web 层、不擅自拼装结果目录；跨进程写 `behavior_key_moments.json` 必须经 `BehaviorStorage` 文件锁。
- **规程层与评估层职责分离**：`rules/` 运行在 Web 进程，只订阅事件流做状态机判定，不做音视频解码与模型推理；`evaluation/` 通过独立 GPU 子进程加载大模型并经 `direct_fn` 直推前端，退出即释放全部显存。

### 2.2 协议契约与时间轴不变量
- **协议字段冻结**：HTTP / WebSocket 协议键（`localSec`、`globalSec`、`totalDuration`、`flow_id`、`flow_type`、`flow_continue_sec`、`"box"` 等）与 Redis 键前缀（`inference:*`、`module:events:*`、`inference:vis_stream:*`）严禁私自改名，规范见 [API.md](API.md) 与 [命名规范.md](命名规范.md)。
- **三条时间轴严禁混用**：
  1. `local_sec` / `localSec`：源视频播放时间轴；
  2. `global_sec` / `globalSec`：推理侧全局对齐时钟（未结束 `expected_sources` 进度的最小值）；
  3. `now`：墙钟时间（`time.time()`），仅用于节流/超时统计，不得替代视频时间。
- **语音时序不变量**：流式进度必须按已解码段结束时间上报（禁止用音频读取游标）；`process_transcribed_words()` 必须按关键词在句中的实际出现位置排序输出，否则 `NormalCommRule` 等状态机序判定失效。

### 2.3 单一事实源（Single Source of Truth）
- **配置**：全部运行参数以 [config.yaml](config.yaml) 为唯一源，代码只允许保留防 `KeyError` 的兜底默认值。
- **命名**：核心概念中英文映射与禁用缩写以 [命名规范.md](命名规范.md) 为唯一源（禁止 `cfg`、`conf`、局部 `box`、`current_time`、单字母变量）。
- **契约与目录说明**：对外接口以 [API.md](API.md) 为唯一源，各目录职责、文件清单、配置键与验证入口以对应 `<dir>/README.md` 为唯一源。
- **原子落盘**：所有 JSON 产物必须通过 [core/base_storage.py](core/base_storage.py) 的 `write_json_atomic()` / `BaseStorage._save_json_atomic()` 落盘。

### 2.4 文档语义同步触发矩阵

只要改动触及下表任一语义变化，**必须在同一次提交中同步更新对应文档**，不得留待后续补写：

| 改动类型 | 必须同步更新的文档 |
|---|---|
| 新增、删除、重命名源码或测试文件 | 所在目录的 `<dir>/README.md`（若为新建目录，同步更新根 [README.md](README.md) 与 [tools/check_docs.py](tools/check_docs.py)） |
| 调整模块职责、进程运行方式（如内嵌/独立进程）、依赖方向或 GPU 拓扑 | 对应目录 `README.md`、上下游目录 `README.md` 及 [assets/architecture.svg](assets/architecture.svg) |
| 增删或修改规程状态机、时间轴 / WS 同步语义、流式语音流水线 | 对应模块 `README.md`、[API.md](API.md) 及对应 SVG（`rules-lifecycle.svg` / `sync-and-timelines.svg` / `voice-pipeline.svg`） |
| 新增或调整 `assets/*.svg` 图示 | [assets/README.md](assets/README.md) 与根 [README.md](README.md) |
| 增删或修改 HTTP 路由、WS 消息字段、`EventTopic`、Redis 键、落盘 JSON 结构 | [API.md](API.md) + 生产方与消费方目录 `README.md` |
| 新增、修改或废弃 [config.yaml](config.yaml) 配置项或默认值语义 | 根 [README.md](README.md) 配置参考表 + 对应模块 `<dir>/README.md` |
| 新增核心概念词或调整变量命名规范 | [命名规范.md](命名规范.md) |
| 修改单元测试覆盖范围、CI 门禁步骤或工具脚本 CLI 参数 | [tests/README.md](tests/README.md)、[tools/README.md](tools/README.md)、根 [README.md](README.md) |

### 2.5 行为回归与防耦合测试原则
- 改动核心算法、状态机、存储格式或门禁工具时，同步补充或更新 `tests/` 离线单元测试。
- 测试应通过**公开方法、发布事件或落盘 JSON** 验证行为契约，避免对内部私有属性做易碎断言，也不得通过删除用例或放宽断言掩盖实现问题。

### 2.6 AI Coding 执行纪律
- **先读后改**：修改任意目录前，先阅读本文件（`AGENTS.md`）、目标目录 `README.md` 与实际源码，不凭记忆引用符号、路径或行为。
- **核实再报**：最终回答只陈述本轮实际读过的文件和实际执行通过的命令输出；若本地缺少 GPU、权重或 `node_modules` 导致部分检查未跑，必须如实标明检查范围与依赖条件。

---

## 三、本地验证命令速查

```bash
python3 tools/check_no_comments.py
python3 tools/check_docs.py
python3 -m compileall -q main.py core modules evaluation rules web tools tests
python3 -m unittest discover -s tests -v
```

前端变更时（需已安装 `frontend/node_modules`）：

```bash
cd frontend && npm run lint && npx prettier --check 'src/**/*.{ts,vue}' && npm run build
```
