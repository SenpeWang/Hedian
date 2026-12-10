# 注视检测模块（`modules/gaze`）

`modules/gaze/` 负责前置视角的头部检测、视线估计、盘台关注区（ROI）分类及集体关注/离台告警。`GazeModule` 内嵌在 [TrackerModule](../tracker/README.md) 主循环中运行，不单独启动系统进程。

## 目录

```text
modules/gaze/
├── __init__.py          # 延迟导出 GazeModule / HeadDetector / GazeEstimator / ROIClassifier / GazeStorage
├── gaze_module.py       # GazeModule：头部裁剪、注视推断、ROI 分类与结果推送
├── head_detector.py     # HeadBox / HeadDetector：ONNX 头部检测
├── gaze_estimator.py    # GazeEstimator：ONNX Gazelle 视线估计
├── roi_classifier.py    # ROIClassifier：IN_ROI / OUTSIDE_ROI / OUTSIDE_FRAME 判定
├── gaze_attention.py    # GazePoint / AttentionResult / GazeAttentionChecker：累计转动位移关注判定
└── storage_gaze.py      # GazeStorage：保存 gaze_key_moments.json
```

## 配置与契约

- **配置段**（[config.yaml](../../config.yaml) `gaze.*`）：`head_conf_th`、`inout_th`、`heatmap_th`、`head_min_size`、`head_max_size`、`head_model`、`gaze_model`；ROI 文件按 `scene.roi` -> `data/ROI_room{id}.json` -> `data/ROI.json` 回退。
- **发布事件（`EventTopic`）**：`GAZE_ATTENTION`（供 `InfoNoticeRule` 判定成员是否关注）、`GAZE_ALERT`（供 `PersonnelStatusRule` 判定持续离开盘台告警）。
- **订阅事件**：`FLOW_STARTED`、`FLOW_ENDED`（在信息通报流程期间驱动关注度采样）。
- **落盘产物**：`{result_dir}/gaze/gaze_key_moments.json`。

## 验证

```bash
python3 -m unittest tests/test_identity_and_gaze.py -v
```
