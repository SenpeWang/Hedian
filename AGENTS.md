# Hedian AI 编码与文档协作约束

本文件是仓库面向现代 AI 编码 IDE（Antigravity、Cursor、Codex、Claude Code、Copilot 等）的**全局协作总控入口（L0）**。所有改动按「**AI 协作铁律（最高优先级）**」「**分支与 PR 审查**」「**研发流程与代码风格**」「**浅层约束**」与「**深层约束**」执行；修改具体子目录时，按需加载对应目录的 `AGENTS.md`（L1）与 `README.md`。

---

## 零、AI 协作铁律（最高优先级）

以下 7 条规则高于一切优化冲动，违反任一条均视为任务失败：

1. **零普通注释，严禁变相注释**：源码与配置禁止 `#`、`//`、非 JSDoc `/* */`、`<!-- -->`；Python 仅允许模块、类与公开函数的 Google 风格 docstring（只陈述契约、`Args`、`Returns`，**禁止在函数体内用裸字符串或冗长 docstring 变相写过程注释**）；前端仅公开导出接口与组件使用 TSDoc（`/** ... */`），另仅放行 `*.d.ts` 指令与 `.sh` 首行 shebang。
2. **改代码必同步文档（实时更新闭环）**：任何影响职责、行为、参数、路由、事件、目录、架构或协作规则的改动，必须在**同一次修改**中同步更新对应文档；若确属纯内部修复且无语义漂移，**必须在最终回复中显式声明「已核对关联文档，无语义变化」**，禁止为了消告警向文档注水。
3. **不可触碰保护区（Protected Zones）**：未经用户明确指令，**严禁擅自修改或替换**：
   - 模型选型、权重文件名、推理精度及 [config.yaml](config.yaml) 中现有模型路径（含 `voice.model_path`）；
   - [evaluation/qwen_evaluator.py](evaluation/qwen_evaluator.py) 中的合规评估 Prompt 模板；
   - [config.yaml](config.yaml) 中已标定的业务与检测阈值（`supervision.*`、`gaze.*`、`behavior.*`、`identity.*`、`voice.*`、`rules.params.*`）；
   - [data/workstations.json](data/workstations.json) 现场标定数据与 [API.md](API.md) 已冻结的协议字段 / Redis 键。
4. **最小变更与禁止顺手重构**：只改动当前任务直接相关的文件与关联文档；禁止顺手重构无关代码、禁止擅自升级依赖（`requirements.txt` / `package.json`）、禁止未经授权执行 `git commit` / `git push` 或破坏性 Git 操作。
5. **先读后改，不确定先问**：修改任意目录前先按需读取目标目录 `AGENTS.md`、`README.md` 与实际源码；遇到规程语义歧义、破坏性接口变更或多种方案权衡时，先与用户确认再动手。
6. **诚实验证，禁止造假**：改动核心逻辑须按 TDD 先补离线单测并跑通（断言公开行为契约，禁止删用例或放宽断言）；若本地缺少 GPU、权重或 `node_modules`，必须在回答中如实标明未运行项。
7. **交付前必跑门禁**：完成编码后必须依次执行 `check_no_comments.py`、`check_docs.py`、`check_docs.py --working-tree`、`compileall`、`ruff`、`ty`、`lint-imports`、单元测试与集成测试。

### 分支与 PR 审查

开发者、管理员和自动化 Agent 都必须遵守以下规则：

- **禁止直推 `main`**：所有变更必须通过独立功能分支提交 Pull Request，通过全部 CI 门禁后再合并到 `main`。
- **强制非作者 Reviewer Approve**：所有 PR 合并前必须由至少一名非作者 Reviewer 明确批准（Approve）；审查后新增或修改变更内容，必须重新核对门禁并再次审查。

### 研发流程与代码风格

- **TDD（测试驱动开发）**：新增功能或修复缺陷须先编写离线单元测试（覆盖下一层真实组件，仅对更深层或外部重依赖使用轻量替身/mock），再实现业务逻辑。
- **强类型设计**：新增与修改代码采用明确类型标注；Python 核心、规程、Web、编排与门禁模块由 `ty check` 校验，前端保持 TypeScript `strict: true` 零错误。
- **逻辑段间留空行**：不同职责或处理阶段（输入校验、数据准备、核心处理、结果返回）之间必须保留一个空行，同一逻辑段内语句保持连续。
- **禁止泛化命名**：Python 普通变量采用 `snake_case`、常量采用 `UPPER_SNAKE_CASE`，**禁止使用 `data`、`info`、`result`、`tmp` 等无法表达业务用途的泛化变量名**及非白名单缩写，涉及数值单位时须附带单位后缀（完整词典与前端命名规范见 [命名规范.md](命名规范.md)）。
- **单文件体量与测试时效性**：单文件超过 1000 行须进行结构审查并按职责/层次边界拆分；每次提交前核对受影响测试是否过时并同步更新或清理，严禁删除有效断言掩盖回归。

---

## 层级渐进式 `AGENTS.md`（按需加载）

根 `AGENTS.md`（L0）仅承载全局铁律、分支审查与跨层通则；修改特定目录前，**按需读取对应目录的 `AGENTS.md`（L1，本层边界、TDD 落点与局部验证命令）和 `README.md`（职责与接口说明）**，不预先加载无关目录文档：

| 目录 | 作用域与核心关注点 | 域级指南（L1） | 目录说明 |
|---|---|---|---|
| `core/` | 总线、同步对齐、原子落盘、fMP4 编码、几何隔离 | [core/AGENTS.md](core/AGENTS.md) | [core/README.md](core/README.md) |
| `modules/` | 多模态感知、`BaseModule` 契约、语音时序与延迟导出 | [modules/AGENTS.md](modules/AGENTS.md) | [modules/README.md](modules/README.md) |
| `rules/` | 五大合规规程状态机、独立性与事件契约 | [rules/AGENTS.md](rules/AGENTS.md) | [rules/README.md](rules/README.md) |
| `evaluation/` | 证据抽取、大模型显存隔离与 Prompt 保护区 | [evaluation/AGENTS.md](evaluation/AGENTS.md) | [evaluation/README.md](evaluation/README.md) |
| `web/` | FastAPI 路由、WS 推送、视觉流转发与多实例隔离 | [web/AGENTS.md](web/AGENTS.md) | [web/README.md](web/README.md) |
| `frontend/` | Vue 3 / TS 严格模式、Prettier 格式与前端契约 | [frontend/AGENTS.md](frontend/AGENTS.md) | [frontend/README.md](frontend/README.md) |
| `tests/` | TDD 分层、离线替身约束与过时用例治理 | [tests/AGENTS.md](tests/AGENTS.md) | [tests/README.md](tests/README.md) |
| `tools/` | 禁注释/文档链接/SVG 门禁脚本与工位标定约束 | [tools/AGENTS.md](tools/AGENTS.md) | [tools/README.md](tools/README.md) |

---

## 总览：浅层约束 vs 深层约束

| 维度 | 约束对象 | 约束内容 | 执行载体 | 违规后果 |
|---|---|---|---|---|
| **浅层约束** | 语法、格式、静态卫生 | Python 编译、`ruff`（`E`/`W`/`F`/`I`/`UP`/`B` + `format`，120 列）、`ty check` 与 `lint-imports`（`uv` 锁定依赖）；前端 ESLint / `npm run format:check` / `vue-tsc` / `vite build` | CI `lint.yml` | **CI 拦截（exit 1）** |
| **浅层约束** | 注释卫生 | 全仓源码与配置禁止普通注释（`#`、`//`、非 JSDoc `/* */`、`<!-- -->`） | `tools/check_no_comments.py` | **CI 拦截（exit 1）** |
| **浅层约束** | 文档与 SVG 门禁 | 必备目录 `README.md`、源码与 `assets/*.svg` 清单一致、全仓相对链接（含 `<dir>/AGENTS.md`）零死链、`config.yaml` 覆盖、SVG XML 与字号（≥ 10px）合规 | `tools/check_docs.py` | **CI 拦截（exit 1）** |
| **浅层约束** | 提交格式与文档同步核对 | Conventional Commits 校验；本地工作区与 PR 阶段输出变更源码的文档同步提醒 | `commitlint.yml`、`check_docs.py`（`--working-tree` / `--pr-diff`） | **commitlint 拦截 / 同步告警** |
| **深层约束** | 架构边界与依赖方向 | 跨层依赖单向、纯逻辑与重依赖隔离、PEP 562 延迟导出、进程与显存隔离 | `.importlinter` + 分层 `AGENTS.md` | **CI 拦截 / Review 打回** |
| **深层约束** | 协议契约与时间轴不变量 | 冻结前后端字段名与 Redis 键、严禁混用三条时间轴、语音进度与关键词时序不可变 | [API.md](API.md) + [命名规范.md](命名规范.md) | **静默断链 / 审查打回** |
| **深层约束** | 保护区与单一事实源 | 严守模型/Prompt/阈值保护区；配置/命名/契约/职责/SVG 唯一定点维护 | `AGENTS.md` 铁律 + 同步触发矩阵 | **文档与配置漂移** |
| **深层约束** | TDD 与行为回归验证 | 先写离线单测覆盖下一层真实组件，断言外部契约而非内部私有状态 | `tests/` + `unittest` | **CI 拦截 / 回归失守** |

---

## 一、浅层约束（机械可验证、CI 硬门禁）

1. **零普通注释红线**
   - 源码与配置文件禁止出现普通注释（`#`、`//`、非 JSDoc `/* */`、`<!-- -->`），由 [tools/check_no_comments.py](tools/check_no_comments.py) 在 CI 强制检查。
   - **唯一放行项**：Python docstring（Google 风格 `Args` / `Returns`，禁用于函数体内充当过程注释）、前端公开导出接口与组件 TSDoc（`/** ... */`）、`*.d.ts` 的 `/// <reference ... />` 指令以及 `.sh` 首行 shebang（`#!...`）。
2. **文档结构、文件清单与 SVG 规范机械同步**
   - 由 [tools/check_docs.py](tools/check_docs.py) 在 CI 强制检查：
     - 全部 15 个受管目录（`core/`、`modules/` 及其 5 个子模块、`rules/`、`evaluation/`、`web/`、`frontend/`、`tools/`、`tests/`、`tests/integration/`、`assets/`）必须存在 `README.md` 且在根 [README.md](README.md) 导航表中可直达；
     - 目录内实际源码文件（Python 目录 `*.py`、前端 `frontend/src/` 的 `*.ts`/`*.vue`/`*.css`、`assets/*.svg`）必须在对应 `<dir>/README.md` 中列出；
     - `<dir>/README.md` 的目录树代码块（`├──` / `└──`）中不能残留已删除或不存在的文件名；
     - 根文档、各目录 `README.md` 与分层 `<dir>/AGENTS.md` 中的所有相对 Markdown 链接不得存在死链；
     - [config.yaml](config.yaml) 的全部 14 个顶层配置段必须在 README 文档中有覆盖说明；
     - `assets/*.svg` 必须为合法 XML、存在显式 `viewBox`、禁止 `<!-- -->` 注释与 `<foreignObject>`/`<script>`/`@import`，且全图有效 `font-size ≥ 10`（规范见 [assets/README.md](assets/README.md)）。
3. **代码质量与构建门禁**
   - Python：通过 `uv sync --frozen --only-group dev`（配合 [.python-version](.python-version) 锁定 Python 3.10）并执行 `uv run --no-sync python -m compileall -q main.py core modules evaluation rules web tools tests`、`uv run --no-sync ruff check .`、`uv run --no-sync ruff format --check .`、`uv run --no-sync ty check`（覆盖 `core/`、`rules/`、`web/`、`evaluation/flow_*.py`、`tools/check_*.py`，配置见 [pyproject.toml](pyproject.toml)）与 `uv run --no-sync lint-imports`（契约定义见 [.importlinter](.importlinter)）。
   - 前端：CI 运行 `npm run lint`、`npm run format:check` 与 `npm run build`（`vue-tsc -b && vite build`）。
4. **提交格式与实时同步核对**
   - 提交信息遵循 [commitlint.config.mjs](commitlint.config.mjs)（`type(scope): subject`，`subject` 使用祈使句简体中文且不加句号）。
   - 本地交付前运行 `uv run --no-sync python tools/check_docs.py --working-tree`，PR 阶段运行 `uv run --no-sync python tools/check_docs.py --pr-diff <base> <head>` 检查源码改动是否遗漏对应 `README.md` 与 `API.md` 核对。

---

## 二、深层约束（架构、契约、生产基线与同步）

### 2.1 层级边界与依赖方向
- **基础设施下沉，绝不反向依赖**：`core/` 只提供总线、配置、路径、原子存储、几何与编码工具，禁止导入 `modules/`、`rules/`、`evaluation/`、`web/`。
- **纯逻辑与重依赖隔离**：`core/`、`rules/`、`web/`、`modules/identity/station_state.py` 与 `tests/` 不得引入 `torch`、`cv2`、`ultralytics` 等重依赖；包级 `__init__.py`（`core/`、`modules/` 及其子包）保持 PEP 562 `__getattr__` 延迟导出。
- **感知模块接口隔离**：感知模块只通过注入的 `EventBus`、`InferenceStream` 与 `PathConfig` 通信，不直接写 Web 层、不擅自拼装结果目录；跨进程写 `behavior_key_moments.json` 必须经 `BehaviorStorage` 文件锁。
- **规程层与评估层职责分离**：`rules/` 运行在 Web 进程，只订阅事件流做状态机判定；`evaluation/` 通过独立 GPU 子进程加载大模型并经 `direct_fn` 直推前端，任务退出即释放全部显存。
- **架构契约机械门禁**：跨层依赖单向性与纯逻辑重依赖隔离由 [.importlinter](.importlinter) 定义，通过 `uv run --no-sync lint-imports` 与 [tests/test_import_contracts.py](tests/test_import_contracts.py) 强制校验。

### 2.2 协议契约与时间轴不变量
- **协议字段冻结**：HTTP / WebSocket 协议键（`localSec`、`globalSec`、`totalDuration`、`flow_id`、`flow_type`、`flow_continue_sec`、`"box"` 等）与 Redis 键前缀（`inference:*`、`module:events:*`、`inference:vis_stream:*`）严禁私自改名，规范见 [API.md](API.md) 与 [命名规范.md](命名规范.md)。
- **三条时间轴严禁混用**：
  1. `local_sec` / `localSec`：源视频播放时间轴；
  2. `global_sec` / `globalSec`：推理侧全局对齐时钟（未结束 `expected_sources` 进度的最小值）；
  3. `now`：墙钟时间（`time.time()`），仅用于节流/超时统计，不得替代视频时间。
- **语音时序不变量**：流式进度必须按已解码段结束时间上报（禁止用音频读取游标）；`process_transcribed_words()` 必须按关键词在句中的实际出现位置排序输出，否则 `NormalCommRule` 等状态机序判定失效。

### 2.3 单一事实源与生产安全红线
- **配置与环境隔离**：全部运行参数以 [config.yaml](config.yaml) 为唯一源，代码只保留防 `KeyError` 兜底默认值；**严禁向版本库提交新的个人本机绝对路径、密钥凭据、模型权重、`frontend/dist/` 或运行日志**，同时未获授权禁止改动既有 `config.yaml` 模型路径与阈值。
- **多实例 Redis 隔离**：`/start` 与 `/reset` 会执行 `flushdb()`；多实例部署必须隔离 `--port` 与 `--redis-db`。
- **命名与契约**：中英文映射与禁用缩写以 [命名规范.md](命名规范.md) 为唯一源；对外接口与消息结构以 [API.md](API.md) 为唯一源。
- **原子落盘**：所有 JSON 产物必须通过 [core/base_storage.py](core/base_storage.py) 的 `write_json_atomic()` / `BaseStorage._save_json_atomic()` 落盘。

### 2.4 文档语义同步触发矩阵

只要改动触及下表任一语义变化，**必须在同一次修改中同步更新对应文档**：

| 改动类型 | 必须同步更新的文档 |
|---|---|
| 新增、删除、重命名源码或测试文件 | 所在目录的 `<dir>/README.md`（若为新建目录，同步更新根 [README.md](README.md) 与 [tools/check_docs.py](tools/check_docs.py)） |
| 调整模块职责、进程运行方式、依赖方向或层内工程约束 | 对应目录 `README.md`、`<dir>/AGENTS.md`、上下游目录 `README.md` 及 [assets/architecture.svg](assets/architecture.svg) |
| 增删或修改规程状态机、时间轴 / WS 同步语义、流式语音流水线 | 对应模块 `README.md`、[API.md](API.md) 及对应 SVG（`rules-lifecycle.svg` / `sync-and-timelines.svg` / `voice-pipeline.svg`） |
| 新增或调整 `assets/*.svg` 图示 | [assets/README.md](assets/README.md) 与根 [README.md](README.md) |
| 增删或修改 HTTP 路由、WS 消息字段、`EventTopic`、Redis 键、落盘 JSON 结构 | [API.md](API.md) + 生产方与消费方目录 `README.md` |
| 经明确授权新增、修改或废弃 [config.yaml](config.yaml) 配置项或默认值语义 | 根 [README.md](README.md) 配置索引 + 对应模块 `<dir>/README.md` |
| 新增核心概念词或调整变量命名规范 | [命名规范.md](命名规范.md) |
| 修改单元测试覆盖范围、CI 门禁步骤或工具脚本 CLI 参数 | [tests/README.md](tests/README.md)、[tools/README.md](tools/README.md)、对应 `<dir>/AGENTS.md`、根 [README.md](README.md) |

---

## 三、本地验证命令速查

```bash
uv sync --frozen --only-group dev
uv run --no-sync python tools/check_no_comments.py
uv run --no-sync python tools/check_docs.py
uv run --no-sync python tools/check_docs.py --working-tree
uv run --no-sync python -m compileall -q main.py core modules evaluation rules web tools tests
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync ty check
uv run --no-sync lint-imports
uv run --no-sync python -m unittest discover -s tests -v
uv run --no-sync python -m unittest discover -s tests/integration -v
```

前端变更时（需已安装 `frontend/node_modules`）：

```bash
cd frontend && npm run lint && npm run format:check && npm run build
```
