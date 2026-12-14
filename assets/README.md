# 架构与语义 SVG 图示（`assets`）

## 定位与职责边界

`assets/` 存放面向 GitHub 渲染优化的纯矢量 SVG 图示，供根 [README.md](../README.md) 直接引用。其中架构图与规程状态机图采用五列/四列全景详图（含进程、GPU 分配、事件流与直推链路），其余图示采用大字号宏观布局。

## 目录

```text
assets/
├── banner.svg              # 项目首图横幅（定位与四大核心标签）
├── architecture.svg        # 5 列系统分层架构与进程 / GPU 拓扑详图（含内嵌模块与 direct_fn 直推）
├── rules-lifecycle.svg     # 五大规程状态机触发信号、活跃判定与落盘闭环详图
├── sync-and-timelines.svg  # 三条时间轴隔离、双通道锁步与同秒稳定排序语义
└── voice-pipeline.svg      # 块级流式语音流水线（6 步蛇形总览）
```

## 图示与源码语义同步对照

| 图示文件 | 展示语义 | 触发同步修改的仓库变更 |
|---|---|---|
| `banner.svg` | 系统总体定位与核心技术标签 | 调整核心技术支柱或系统总体定位 |
| `architecture.svg` | 5 列数据流、进程/内嵌拓扑、GPU 分配与 `direct_fn` 直推链路（`perception/` · `runtime/` · `interfaces/`） | 调整模块内嵌/独立进程方式、默认 GPU 分配或核心数据流向 |
| `rules-lifecycle.svg` | 五大规程触发信号、核心判定、结束条件与落盘路径 | 增删规程类、调整核心触发/闭环条件或落盘文件名 |
| `sync-and-timelines.svg` | 三条时间轴隔离、双通道锁步与同秒稳定排序规则 | 调整时间轴职责、WS 双通道或流程通知排序规则 |
| `voice-pipeline.svg` | 增量拉流、环形缓冲、在线切片、逐段解码、跨段成句与按序输出 | 调整流式语音流水线阶段划分或核心时序不变量 |

## 生产维护与字号规范

为保证在 GitHub 页面及明暗双主题下均保持可读与结构合规，所有 `.svg` 必须遵守以下规范（由 [tools/check_docs.py](../tools/check_docs.py) 在 CI 强制校验）：

1. **字号合规（`viewBox` 宽 `1200` 坐标系）**：
   - 全图**任何文本有效字号不得低于 `10px`**（CI 硬拦截 `< 10px`）；
   - `architecture.svg` / `rules-lifecycle.svg` 详图保持 `≥ 10px`，`banner.svg` / `sync-and-timelines.svg` / `voice-pipeline.svg` 保持 `≥ 20px` 大字号布局。
2. **纯 SVG 1.1 与零注释**：仅使用标准 SVG 原语；禁止 `<foreignObject>`、`<script>`、外部字体 `@import` 与 `<!-- -->` XML 注释。
3. **明暗主题双适配**：必须声明显式 `viewBox="0 0 W H"`、匹配 `width`/`height` 与铺底不透明圆角 `<rect>`。

## 本地验证

```bash
python3 tools/check_docs.py
python3 -m unittest tests/test_check_docs.py -v
```
