# 仓库工具脚本（`tools`）

## 定位与职责边界

`tools/` 提供独立于在线推理主链路的**离线标定工具**与**CI 静态门禁检查器**，所有脚本均可在仓库根目录直接通过 `python3` 运行，不参与在线服务进程调度。

## 目录

```text
tools/
├── calibrate_anchors.py   # 根据视频身份锁定轨迹自动计算工位基准点（anchor）
├── check_no_comments.py   # 全仓源码与配置零普通注释门禁检查器
└── check_docs.py          # 目录 README、源码/SVG 清单、死链、配置覆盖与 SVG 字号门禁
```

## 脚本职责与规则

| 脚本 | 核心能力 | 关键参数与退出语义 |
|---|---|---|
| `calibrate_anchors.py` | 读取身份锁定期间人形中心坐标中位数输出工位 `anchor` | `--video`（必填）、`--room`（默认 `"1"`）、`--frames`（默认 `900`）、`--config`（默认 `config.yaml`） |
| `check_no_comments.py` | 词法与 AST 双重扫描全仓源码与配置，禁止 `#`、`//`、非 JSDoc `/* */`、`<!-- -->` 及 Python 非 docstring 裸字符串；仅保留 docstring/TSDoc、`*.d.ts` 指令与 `.sh` shebang | 无违例退出 `0`，检出违例退出 `1` |
| `check_docs.py` | 校验 17 个受管目录 `README.md`、源码/`assets/*.svg` 清单覆盖、目录树陈旧项、根文档与各目录 `README.md` / `AGENTS.md` 相对死链、反引号代码路径与退役目录禁引、`config.yaml` 14 个顶层配置段覆盖、`EventTopic` 与 `API.md` 双向对齐，以及 SVG XML 合法性、零注释、无脚本与 `font-size ≥ 10px` | 默认模式违例退出 `1`；`--working-tree` 与 `--pr-diff BASE HEAD` 加 `--strict` 时未同步且无豁免（`no-doc-change` 标签或 `Docs: none (<原因>)`）直接退出 `1` |

## 生产运维与扩展约束

- `calibrate_anchors.py` 输出坐标用于人工核对并写入 [data/workstations.json](../data/workstations.json) 的 `rooms.<room>.<身份>.anchor`。
- `check_no_comments.py` 与 `check_docs.py` 均为 [.github/workflows/lint.yml](../.github/workflows/lint.yml) 的 CI 强制门禁；新增受管目录或配置校验规则时，须同步补充 [tests/README.md](../tests/README.md) 对应单元测试。

## 本地验证

```bash
uv run --no-sync python tools/check_no_comments.py
uv run --no-sync python tools/check_docs.py
uv run --no-sync python tools/check_docs.py --working-tree --strict
uv run --no-sync python -m unittest tests/test_check_no_comments.py tests/test_check_docs.py -v
```
