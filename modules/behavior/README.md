# 行为检测模块（`modules/behavior`）

`modules/behavior/` 负责操作台（`camPOP`）的手指指向屏幕/文件检测，以及供前置视角复用的举手检测（`HandRaiser`）。`BehaviorModule` 作为独立进程运行并输出 `pop` 视觉流，而 `HandRaiser` 由 [TrackerModule](../tracker/README.md) 直接调用，两者通过带文件锁的 `BehaviorStorage` 安全写入同一结果文件。

## 目录

```text
modules/behavior/
├── __init__.py          # 延迟导出 BehaviorModule / HandRaiser / FingerScreenDetector / FingerFileDetector / BehaviorStorage
├── behavior_module.py   # BehaviorModule：camPOP YOLO 四分类 + MediaPipe 指向手势识别主循环
├── base_detector.py     # BaseDetector：冷却节流与统一事件构建基类
├── screen_detector.py   # FingerScreenDetector：手指指向屏幕/机箱多边形检测器
├── file_detector.py     # FingerFileDetector：手指指向文件检测器（含遮挡宽限与合并窗口）
├── hand_raiser.py       # HandRaiser / is_hand_up：举手检测（由 TrackerModule 在 camFRONT 调用）
├── behavior_utils.py    # 几何距离、IoU/包含比、PoseTools、PoseEMAFilter、judge_pointing
├── behavior_vis.py      # 机箱 4 区域 ROI 定义（SCREEN_POLYGONS）与框/关键点绘制
└── storage_behavior.py  # BehaviorStorage：跨进程 fcntl 文件锁追加与收尾去重合并
```

## 配置与契约

- **配置段**（[config.yaml](../../config.yaml) `behavior.*`）：`detection.*`（YOLO 权重、跳帧 `frame_step`、MediaPipe 阈值与四分类置信度门限）、`finger_screen.*`、`finger_file.*`；举手参数使用 `supervision.*`（`consec_raise`、`consec_idle`、`cooldown_sec`、`hand_frame_step`）。
- **发布事件（`EventTopic`）**：`BEHAVIOR_HAND_RAISED`、`BEHAVIOR_FINGER_SCREEN`、`BEHAVIOR_FINGER_FILE`。
- **视觉流与落盘**：推送 `behavior` 事件与 `inference:vis_stream:pop`；结果写入 `{result_dir}/behavior/behavior_key_moments.json`。

## 验证

```bash
python3 -m unittest tests/test_behavior_utils.py -v
```
