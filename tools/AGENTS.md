# 工具脚本协作指南（`tools`）

全局铁律、PR 审查与编码总则见 [根 AGENTS.md](../AGENTS.md)；工具参数与退出码语义见 [README.md](README.md)。

## 职责与门禁边界

- [check_no_comments.py](check_no_comments.py) 与 [check_docs.py](check_docs.py) 是 CI 强制门禁，且均受 `ty check` 强类型检查。
- 跳过扫描目录（如 `.venv`、`.ruff_cache`、`.import_linter_cache`）须保持两脚本与根目录 `.gitignore` 一致，防止工具缓存产物误触发门禁失败。
- [calibrate_anchors.py](calibrate_anchors.py) 属离线人工标定辅助工具，输出坐标须经人工核对后写入 [data/workstations.json](../data/workstations.json)，禁止自动覆写现场标定文件。

## TDD、风格与变更同步

- 修改任一门禁检查规则或新增校验项前，先在 [tests/test_check_no_comments.py](../tests/test_check_no_comments.py) 或 [tests/test_check_docs.py](../tests/test_check_docs.py) 补充正反例单测，再更新脚本实现。
- 若变更工具 CLI 参数或检查覆盖范围，须同步更新 [README.md](README.md)。
- 保持零普通注释、逻辑段空行、明确类型标注与具名变量（禁止 `data`/`info`/`result`/`tmp`）。

## 局部验证

```bash
uv run --no-sync ty check tools/check_docs.py tools/check_no_comments.py
uv run --no-sync python -m unittest tests/test_check_no_comments.py tests/test_check_docs.py -v
```
