# 仓库工具脚本（`tools`）

`tools/` 存放独立于在线推理主链路的运维标定脚本与静态门禁工具，可直接在项目根目录通过 `python3` 运行。

## 脚本清单

| 脚本 | 用途 | 关键参数 / 规则 |
|---|---|---|
| `calibrate_anchors.py` | 根据视频中人脸身份锁定期间的人体中心中位数自动标定工位基准点（`anchor`） | `--video`（必填）、`--room`（默认 `"1"`）、`--frames`（默认 `900`）、`--config`（默认 `config.yaml`） |
| `check_no_comments.py` | CI 静态门禁：扫描全仓源码与配置，禁止保留普通注释（`#`、`//`、非 JSDoc `/* */`、`<!-- -->`） | 放行 Python docstring、前端 TSDoc（`/** ... */`）与 `*.d.ts` 的 `/// <reference ... />`；无违例退出 `0`，否则退出 `1` |
| `check_docs.py` | CI 文档与 SVG 门禁：校验各目录 `README.md`、源码与 `assets/*.svg` 清单、陈旧目录树、相对链接、`config.yaml` 覆盖及 SVG XML/字号（≥ 20px）；支持 `--pr-diff BASE HEAD` | 无 `--pr-diff` 时违例退出 `1`；`--pr-diff` 仅输出 `::warning::` 提醒并退出 `0` |

## 常用命令

```bash
python3 tools/calibrate_anchors.py --video data/videos/camFRONT.mpg --room 1 --frames 900
python3 tools/check_no_comments.py
python3 tools/check_docs.py
```

`calibrate_anchors.py` 输出可直接填入 [data/workstations.json](../data/workstations.json) 的 `rooms.<room>.<身份>.anchor`。`check_no_comments.py` 与 `check_docs.py` 均已接入 [.github/workflows/lint.yml](../.github/workflows/lint.yml)，并分别附带单元测试 [tests/test_check_no_comments.py](../tests/test_check_no_comments.py) 与 [tests/test_check_docs.py](../tests/test_check_docs.py)。
