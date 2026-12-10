# 架构与语义 SVG 图示（`assets`）

`assets/` 存放面向 GitHub 渲染优化的纯矢量 SVG 图示，供根 [README.md](../README.md) 直接引用，以宏观视角直观展示系统整体架构、五大规程状态机、时间轴隔离与流式语音流水线。

## 目录

```text
assets/
├── banner.svg              # 项目首图横幅（定位与核心标签）
├── architecture.svg        # 5 层系统整体架构（模块边界与直推流向）
├── rules-lifecycle.svg     # 五大规程状态机总览（触发、判定与闭环）
├── sync-and-timelines.svg  # 时间轴隔离、双通道锁步与同秒稳定排序
└── voice-pipeline.svg      # 块级流式语音流水线（6 步端到端阶段）
```

## 图示与源码语义同步对照

当仓库实现或拓扑发生宏观语义变更时，必须按以下对应关系同步修改对应 SVG 文件：

| 图示文件 | 展示语义 | 触发同步修改的仓库变更 |
|---|---|---|
| `banner.svg` | 系统总体定位与核心技术标签 | 增删核心感知维度或替换主干能力模型 |
| `architecture.svg` | 5 层整体架构、感知子进程/GPU 分布与评估直推链路 | 调整模块分层职责、默认 GPU 分配或核心数据流向 |
| `rules-lifecycle.svg` | 五大规程触发信号、核心判定与评估/告警闭环 | 增删规程类或调整宏观触发/闭环语义 |
| `sync-and-timelines.svg` | 三条时间轴隔离、双通道锁步、状态量 vs 事件流、同秒排序 | 调整时间轴职责、WS 双通道或流程通知排序规则 |
| `voice-pipeline.svg` | 增量拉流、环形缓冲、在线切片、逐段解码、跨段成句与按序输出 | 调整流式语音流水线阶段划分或核心时序不变量 |

## SVG 编写与字号规范

为确保在 GitHub 网页正文栏（约 890px 宽，约 `0.74×` 缩放）及明暗双主题下均保持清晰可读，所有 `.svg` 必须聚焦**宏观架构与模块职责**（不堆砌文件名、配置键名等细粒度细节），并遵守以下硬规范（由 [tools/check_docs.py](../tools/check_docs.py) 在 CI 强制校验）：

1. **全图零小字（`viewBox` 宽 `1200` 坐标系）**：
   - 全图**任何文本有效字号不得低于 `20px`**（CI 硬拦截 `< 20px`）；
   - 正文与标签统一使用 **`20px ~ 22px`**（缩放后约 `15 ~ 16px`），模块/分区标题 **`22px ~ 26px`**，图表主标题 **`36px`**，横幅主标题 **`52px`**。
2. **纯 SVG 1.1 与零注释**：仅使用标准 SVG 原语（`<rect>` / `<path>` / `<line>` / `<circle>` / `<text>` / `<tspan>` / `<defs>`）；禁止 `<foreignObject>`、`<script>`、外部字体 `@import` 与 `<!-- -->` XML 注释。
3. **明暗主题双适配**：必须声明显式 `viewBox="0 0 W H"`、匹配的 `width`/`height` 与铺底不透明圆角 `<rect>`，避免 GitHub 深色模式下黑字不可见。
4. **宽卡防溢出**：采用纵向分层或宽卡片排版，避免窄列导致中文挤压或出框。

## 本地校验

```bash
python3 tools/check_docs.py
python3 -m unittest tests/test_check_docs.py -v
```
