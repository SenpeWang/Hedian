# AI 编码协作入口

修改任何代码或文档前，请先阅读 [AGENTS.md](AGENTS.md) 中的**零、AI 协作铁律**、分支与 PR 审查、研发流程与代码风格，并按需加载对应目标目录的 `<dir>/AGENTS.md` 与 `<dir>/README.md`。重点守住以下底线：

1. **零普通注释**：除 docstring（仅契约与 `Args`/`Returns`）与公开导出 TSDoc 外，禁止普通注释或变相步骤字符串。
2. **改代码必同步文档**：按触发矩阵同批更新文档，或运行 `--working-tree` 核对并显式声明无语义漂移。
3. **保护区不可越界**：未经明确指令，严禁擅自更改模型选型/路径、评估 Prompt、[config.yaml](config.yaml) 业务阈值、[data/workstations.json](data/workstations.json) 与冻结协议键。
4. **PR 审查与工程规范**：禁止直推 `main`，所有 PR 须至少一名非作者 Reviewer Approve；遵循 TDD、强类型设计、逻辑段间留空行与禁止 `data`/`info`/`result`/`tmp` 泛化命名。

## 基准文档导航

- 系统总览与生产部署：[README.md](README.md)
- 接口、事件与 Redis 契约：[API.md](API.md)
- 领域词典与命名规范：[命名规范.md](命名规范.md)
- 宏观 SVG 图示与规范：[assets/README.md](assets/README.md)

## 本地提交前一键检查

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
