# 架构与语义 SVG 图示（`assets`）

`assets/` 存放面向 GitHub 渲染优化的极简宏观 SVG 图示，供根 [README.md](../README.md) 直接引用；仅保留核心架构骨架与模块边界，具体字段与参数细节由正文与各目录 `README.md` 承担。

## 目录

```text
assets/
├── banner.svg              # 项目首图横幅（定位与三大技术支柱）
├── architecture.svg        # 系统整体架构（5 阶段主链路 + 调度与服务底座）
├── rules-lifecycle.svg     # 五大规程体系总览（流程评估闭环 + 状态监控告警）
├── sync-and-timelines.svg  # 时间轴隔离与前后端双通道同步
└── voice-pipeline.svg      # 流式语音处理流水线（4 阶段端到端总览）
```

## 图示与源码语义同步对照

当仓库发生**宏观架构或核心流程调整**时，按以下对照关系同步更新对应 SVG：

| 图示文件 | 展示语义 | 触发同步修改的仓库变更 |
|---|---|---|
| `banner.svg` | 系统总体定位与核心支柱标签 | 调整核心技术支柱或系统总体定位 |
| `architecture.svg` | 5 阶段业务主链路 + 底层调度与服务底座 | 增删系统层级或调整模块间宏观依赖关系 |
| `rules-lifecycle.svg` | 四类流程评估闭环与人员状态监控告警 | 增删规程类别或调整宏观产出链路 |
| `sync-and-timelines.svg` | 三条时间轴隔离与双通道实时同步 | 调整时间轴职责或前后端同步模式 |
| `voice-pipeline.svg` | 流式语音 4 阶段端到端链路 | 调整流式语音流水线宏观阶段划分 |

## SVG 编写与字号规范

为保证在 GitHub 页面（约 890px 宽，约 `0.74×` 缩放）下直观易读，所有 `.svg` 必须遵守以下规范（由 [tools/check_docs.py](../tools/check_docs.py) 在 CI 强制校验）：

1. **极简宏观与全图零小字（`viewBox` 宽 `1200` 坐标系）**：
   - 每张卡片仅保留核心标题与 4~8 字短语，禁止堆砌文件名、配置键名、内部函数名或长段解释；
   - 全图**任何文本有效字号不得低于 `20px`**（CI 硬拦截 `< 20px`）；正文/标签 `20–22px`，模块标题 `24–28px`，图表主标题 `36px`，横幅主标题 `54px`。
2. **纯 SVG 1.1 与零注释**：仅使用标准 SVG 原语（`<rect>` / `<path>` / `<line>` / `<circle>` / `<text>` / `<tspan>` / `<defs>`）；禁止 `<foreignObject>`、`<script>`、外部字体 `@import` 与 `<!-- -->` XML 注释。
3. **明暗主题双适配**：必须声明显式 `viewBox="0 0 W H"`、匹配的 `width`/`height` 与铺底不透明圆角 `<rect>`。

## 本地校验

```bash
python3 tools/check_docs.py
python3 -m unittest tests/test_check_docs.py -v
```
