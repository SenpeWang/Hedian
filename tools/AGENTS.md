# 工具脚本协作指南（`tools`）

全局铁律与编码规范见 [AGENTS.md](../AGENTS.md)；参数与退出码语义见 [README.md](README.md)。

## 域内硬约束与门禁覆盖范围

- **强制门禁与类型**：[check_no_comments.py](check_no_comments.py)（拦截普通注释及 Python 非 docstring 裸字符串）与 [check_docs.py](check_docs.py) 均为 CI 强制门禁且受 `ty check` 校验；缓存跳过目录（`.venv`、`.ruff_cache`、`.import_linter_cache`）须与根目录 `.gitignore` 保持一致。
- **文档与 SVG 门禁规则（`check_docs.py`）**：校验 17 个受管目录 `README.md` 存在且在根 [README.md](../README.md) 可直达；核对源码与 `assets/*.svg` 清单覆盖及目录树零陈旧文件名；校验根文档、`README.md` 与 `<dir>/AGENTS.md` 相对链接零死链、反引号路径存在性与零退役目录引用；校验 [config.yaml](../config.yaml) 全部 14 个顶层配置段覆盖及 `EventTopic` 与 [API.md](../API.md) 双向对齐；校验 `assets/*.svg` 合法 XML、显式 `viewBox`、零注释、无 `<foreignObject>`/`<script>`/`@import` 与 `font-size ≥ 10px`；PR 门禁启用 `--strict` 默认阻断，仅认 `no-doc-change` 标签或 `Docs: none (<原因>)`。
- **软链接不变量**：根目录 `CLAUDE.md` 必须保持为指向 `AGENTS.md` 的相对软链接，由 [tests/test_check_docs.py](../tests/test_check_docs.py) 守护。
- **标定保护**：[calibrate_anchors.py](calibrate_anchors.py) 输出须人工核对后再写入 [data/workstations.json](../data/workstations.json)。
- **TDD 要求**：调整门禁规则或跳过清单前，先在 [tests/test_check_no_comments.py](../tests/test_check_no_comments.py) 或 [tests/test_check_docs.py](../tests/test_check_docs.py) 补充正反例单测，并同步 [README.md](README.md)。

## 局部验证

```bash
uv run --no-sync ty check tools/check_docs.py tools/check_no_comments.py
uv run --no-sync python -m unittest tests/test_check_no_comments.py tests/test_check_docs.py -v
```
