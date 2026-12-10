# AI 编码协作入口

本仓库全部编码约束、架构边界、生产基线、文档与 SVG 同步触发矩阵统一维护在 [AGENTS.md](AGENTS.md)，修改任何代码或文档前请先完整阅读。

## 基准文档导航

- 系统总览与生产部署：[README.md](README.md)
- 接口、事件与 Redis 契约：[API.md](API.md)
- 领域词典与命名规范：[命名规范.md](命名规范.md)
- 宏观 SVG 图示与规范：[assets/README.md](assets/README.md)

## 本地提交前一键检查

```bash
python3 tools/check_no_comments.py
python3 tools/check_docs.py
python3 -m compileall -q main.py core modules evaluation rules web tools tests
python3 -m unittest discover -s tests -v
```
