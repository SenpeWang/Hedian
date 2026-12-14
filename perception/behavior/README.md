# 行为与指向检测（`perception/behavior`）

## 定位与职责边界

`perception/behavior/` 负责操作台近景视角（`camPOP`）的手指屏幕与指向文件识别，以及供正面视角复用的举手检测（`HandRaiser`）。`BehaviorModule` 作为独立 GPU 1 子进程运行并推流 `pop` 标注视频，而 `HandRaiser` 内嵌于 [TrackerModule](../tracker/README.md) 调用（通过 [perception/types.py](../types.py) 的 `STrack` 解耦）；两者通过带文件锁的 `BehaviorStorage` 安全写同一关键时刻文件。

## 目录

```text
perception/behavior/
├── __init__.py          # 延迟导出 BehaviorModule / HandRaiser / FingerScreenDetector / FingerFileDetector / BehaviorStorage
├── behavior_module.py   # BehaviorModule：camPOP YOLO 四分类 + MediaPipe 21 关键点主循环
├── base_detector.py     # BaseDetector：事件冷却节流与统一事件结构基类
├── screen_detector.py   # FingerScreenDetector：手指指向机箱/屏幕多边形检测器
├── file_detector.py     # FingerFileDetector：手指指向文件检测器（含遮挡宽限与合并窗口）
├── hand_raiser.py       # HandRaiser / is_hand_up：举手检测（由 TrackerModule 在 camFRONT 调用）
├── behavior_utils.py    # 几何距离、IoU/包含比、PoseTools、PoseEMAFilter、judge_pointing
├── behavior_vis.py      # 机箱多边形区域定义（SCREEN_POLYGONS）与框/手势关键点绘制
└── storage_behavior.py  # BehaviorStorage：跨进程 fcntl 文件锁追加写与收尾合并
```

## 核心契约、配置与产物

- **配置段**（[config.yaml](../../config.yaml)）：`behavior.detection.*`（四分类模型 `weights`、角色姿态 `pose_model`、可选 `union_weights`、跳帧 `frame_step` 与手势角度/置信度融合门限）、`behavior.finger_screen.*`、`behavior.finger_file.*`；举手防抖与冷却参数位于 `supervision.*`。
- **发布事件**：`BEHAVIOR_HAND_RAISED`、`BEHAVIOR_FINGER_SCREEN`、`BEHAVIOR_FINGER_FILE`（后两者同时判别操作人角色：`机组长` / `操作员` / `机组长和操作员`）。
- **流与产物**：推送 `behavior` 事件流并写入 `inference:vis_stream:pop`；结果安全落盘至 `{result_dir}/behavior/behavior_key_moments.json`。

## 生产运维与协同约束

- **跨进程锁不可绕过**：由于 `TrackerModule`（`HandRaiser`）与 `BehaviorModule` 跨进程并发写入同一份 `behavior_key_moments.json`，所有追加与合并写入必须经 `BehaviorStorage` 完成。
- **手框并集召回**：若小手或遮挡手漏检率偏高，可检查 `behavior.detection.union_weights` 与 `union_iou` 是否按现场模型启用。

## 本地验证

```bash
python3 -m unittest tests/test_behavior_utils.py -v
```
