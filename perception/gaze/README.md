# 注视关注度与离盘检测（`perception/gaze`）

## 定位与职责边界

`perception/gaze/` 负责正面视角的头部检测、Gazelle 视线估计、盘台关键区（`ROI`）分类以及成员关注/集体离盘告警。`GazeModule` 内嵌运行于 [TrackerModule](../tracker/README.md) 主循环，不单独拉起系统进程，也不独立推流视频。

## 目录

```text
perception/gaze/
├── __init__.py          # 延迟导出 GazeModule / HeadDetector / GazeEstimator / ROIClassifier / GazeStorage
├── gaze_module.py       # GazeModule：头部裁剪、注视估计、ROI 分类与结果推送
├── head_detector.py     # HeadBox / HeadDetector：ONNX 头部检测
├── gaze_estimator.py    # GazeEstimator：ONNX Gazelle 视线估计
├── roi_classifier.py    # ROIClassifier：IN_ROI / OUTSIDE_ROI / OUTSIDE_FRAME 分类判定
├── gaze_attention.py    # GazePoint / AttentionResult / GazeAttentionChecker：累计转动位移关注判定
└── storage_gaze.py      # GazeStorage：保存 gaze_key_moments.json
```

## 核心契约、配置与产物

- **配置段**（[config.yaml](../../config.yaml) `gaze.*`）：`head_conf_th`、`inout_th`、`heatmap_th`、`head_min_size`、`head_max_size`、`head_model`、`gaze_model`；`ROI` 路径按 `scene.roi` → `data/ROI_room{id}.json` → `data/ROI.json` 顺序回退解析。
- **发布事件**：`GAZE_ATTENTION`（供 `InfoNoticeRule` 判定通报关注度）、`GAZE_ALERT`（供 `PersonnelStatusRule` 判定持续离盘违规）。
- **订阅事件**：`FLOW_STARTED`、`FLOW_ENDED`（在信息通报流程窗口内驱动关注度统计）。
- **流与产物**：推送 `gaze` 实时关注状态并落盘 `{result_dir}/gaze/gaze_key_moments.json`。

## 生产运维与降级说明

- 若当前机室未配置 `ROI` 文件，系统日志会告警提示并自动降级为默认关注度判定，不会阻断主流程运行；
- 关闭 `modules.gaze` 时自动跳过头部与视线 ONNX 模型加载并从 `expected_sources` 剔除。

## 本地验证

```bash
python3 -m unittest tests/test_identity_and_gaze.py -v
```
