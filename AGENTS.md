# Hedian AI 协作总控入口（L0）

本文件仅承载全仓通则与渐进式加载导航（[CLAUDE.md](CLAUDE.md) 为指向本文件的软链接，修改本文件即同步生效）。修改具体目录或专题前，**按需读取对应 L1 `<dir>/AGENTS.md` 与 `<dir>/README.md`**，不预先加载无关目录文档。

## 一、协作铁律（最高优先级）

1. **仅保留 Docstring（零普通注释）**：全仓源码与配置只允许存在 docstring/TSDoc，禁止 `#`、`//`、非 JSDoc `/* */`、`<!-- -->` 及函数体内裸字符串变相注释；Python 仅保留模块、类与函数/方法的 Google 风格 docstring（只陈述契约、`Args`、`Returns`）；前端仅保留 TSDoc（`/** ... */`），另仅放行 `*.d.ts` 指令与 `.sh` 首行 shebang。
2. **改代码必同步文档**：触及职责、行为、参数、协议、目录或门禁的改动，必须在**同一次修改**中同步更新对应文档；纯内部修复无语义漂移时，在最终回复中显式声明「已核对关联文档，无语义变化」。
3. **不可触碰保护区**：未经明确指令，严禁修改模型选型与路径、[evaluation/qwen_evaluator.py](evaluation/qwen_evaluator.py) 的评估 Prompt 模板、[config.yaml](config.yaml) 业务与检测阈值、[data/workstations.json](data/workstations.json) 现场标定数据与 [API.md](API.md) 冻结字段。
4. **最小变更**：只改任务直接相关文件；禁止顺手重构无关代码、擅自升级 `requirements.txt` / `package.json` 依赖或未经授权提交/推送。
5. **先读后改**：改动前先按需读取目标目录 `AGENTS.md`、`README.md` 与实际源码；存在语义歧义或方案权衡时先确认。
6. **诚实验证**：改动核心逻辑须按 TDD 跑通离线单测；本地缺少 GPU、权重或 `node_modules` 时如实标明未运行项，严禁删用例或放宽断言。
7. **交付必跑门禁**：完成编码后执行第五节全套本地校验命令。

## 二、分支、PR 与编码规范

- **禁止直推 `main`**：所有变更必须通过独立功能分支提交 Pull Request，跑通全部 CI 门禁后再合并；PR 若改动代码未同步对应 `README.md` / `API.md`，CI `--strict` 门禁将直接阻断，纯内部无语义改动须打 `no-doc-change` 标签或在正文写明 `Docs: none (<原因>)`；追加提交后须重新核对门禁、文档与保护区。
- **TDD**：新增功能或修复缺陷须先写离线单测（驱动下一层真实组件，仅对更深层或外部重依赖用替身），再实现业务逻辑。
- **强类型设计**：新增与修改代码须带明确类型标注；Python 受 `ty check` 校验，前端保持 TypeScript `strict: true` 零错误。
- **逻辑段留空行**：输入校验、数据准备、核心处理、结果返回等不同职责阶段间保留一个空行，同段内语句连续。
- **禁止泛化命名**：Python 普通变量用 `snake_case`、常量用 `UPPER_SNAKE_CASE`，禁止 `data`、`info`、`result`、`tmp` 泛化变量名与非白名单缩写，数值须带单位后缀（完整词典见 [命名规范.md](命名规范.md)）。
- **单文件体量与测试时效**：单文件超 1000 行须按职责/层次审查拆分；每次提交前清理或更新因实现演进失效的过时测试。

## 三、按需加载导航（渐进式披露）

- **专题权威文档**：系统与部署 [README.md](README.md) · 协议与 Redis 契约 [API.md](API.md) · 命名词典 [命名规范.md](命名规范.md) · 跨层依赖契约 [.importlinter](.importlinter) · SVG 规范 [assets/README.md](assets/README.md)。

| 目录 | 作用域与核心关注点 | 域级指南（L1） | 目录说明 |
|---|---|---|---|
| `infra/` | 配置、路径、机室场景、原子落盘、Redis 连接池、日志与纯几何 | [infra/AGENTS.md](infra/AGENTS.md) | [infra/README.md](infra/README.md) |
| `runtime/` | 跨进程中间件：`EventBusMiddleware`、`InferenceStreamMiddleware`、`InferenceSyncMiddleware`、`VisEncoderMiddleware` | [runtime/AGENTS.md](runtime/AGENTS.md) | [runtime/README.md](runtime/README.md) |
| `perception/` | 多模态感知、`BaseModule` 契约、共享 `STrack` 类型、语音时序与延迟导出 | [perception/AGENTS.md](perception/AGENTS.md) | [perception/README.md](perception/README.md) |
| `rules/` | 五大合规规程状态机、独立性与事件契约 | [rules/AGENTS.md](rules/AGENTS.md) | [rules/README.md](rules/README.md) |
| `evaluation/` | 证据抽取、大模型显存隔离与 Prompt 保护区 | [evaluation/AGENTS.md](evaluation/AGENTS.md) | [evaluation/README.md](evaluation/README.md) |
| `orchestrator/` | 应用编排、CUDA 环境引导、推理子进程管理与服务装配 | [orchestrator/AGENTS.md](orchestrator/AGENTS.md) | [orchestrator/README.md](orchestrator/README.md) |
| `interfaces/` | FastAPI 路由、WS 推送、视觉流转发与多实例隔离 | [interfaces/AGENTS.md](interfaces/AGENTS.md) | [interfaces/README.md](interfaces/README.md) |
| `frontend/` | Vue 3 / TS 严格模式、Prettier 格式与前端契约 | [frontend/AGENTS.md](frontend/AGENTS.md) | [frontend/README.md](frontend/README.md) |
| `tests/` | TDD 分层、离线替身约束与过时用例治理 | [tests/AGENTS.md](tests/AGENTS.md) | [tests/README.md](tests/README.md) |
| `tools/` | 禁注释/文档/链接/SVG 门禁细则与工位标定约束 | [tools/AGENTS.md](tools/AGENTS.md) | [tools/README.md](tools/README.md) |

## 四、文档同步触发矩阵

| 改动类型 | 必须同步更新的文档 |
|---|---|
| 新增、删除、重命名源码、测试或 SVG | 对应 `<dir>/README.md`（新建目录同步根 [README.md](README.md) 与 [tools/check_docs.py](tools/check_docs.py)；SVG 同步 [assets/README.md](assets/README.md)） |
| 调整模块职责、依赖方向、层内工程约束 | 对应目录 `README.md`、`<dir>/AGENTS.md`、上下游 `README.md` 及 [assets/architecture.svg](assets/architecture.svg) |
| 修改规程状态机、同步/时间轴、语音流水线、HTTP/WS/Redis 契约 | [API.md](API.md)、生产/消费方 `<dir>/README.md` 及对应 SVG |
| 经授权调整 [config.yaml](config.yaml) 或命名规则 | 根 [README.md](README.md) / `<dir>/README.md` 或 [命名规范.md](命名规范.md) |
| 修改测试范围、CI 门禁步骤或工具 CLI | [tests/README.md](tests/README.md)、[tools/README.md](tools/README.md)、对应 `<dir>/AGENTS.md`、根 [README.md](README.md) |

## 五、本地验证命令速查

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

前端变更时（需已安装 `frontend/node_modules`）：`cd frontend && npm run lint && npm run format:check && npm run build`。
