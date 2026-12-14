# 多目标跟踪与前置调度（`perception/tracker`）

## 定位与职责边界

`perception/tracker/` 负责正面视角（`camFRONT`）的人员检测、多目标跟踪（OC-SORT + ByteTrack）、双人监护距离监控与在岗人数统计，同时作为前置视角调度中心内嵌驱动 [gaze](../gaze/README.md)、[HandRaiser](../behavior/README.md) 与可选内嵌的 [identity](../identity/README.md)，并将标注帧经 `VisEncoderMiddleware` 写入 `front` fMP4 流。本模块**不处理** `camPOP` 手指检测或语音识别。

## 目录

```text
perception/tracker/
├── __init__.py               # 延迟导出 TrackerModule / ObjectDetector / MultiObjectTracker / TrackerStorage
├── tracker_module.py         # TrackerModule：正面视角主循环与内嵌子模块编排
├── object_detector.py        # ObjectDetector：YOLO 人员检测与姿态关键点提取
├── ocsort_bytetrack.py       # OCSORTByteTracker / Tracklet / OCSORTKalman 跟踪算法
├── multi_object_tracker.py   # MultiObjectTracker：工位 anchor 身份分配与跟踪封装（复用 perception.types.STrack）
├── storage_tracker.py        # TrackerStorage：原子落盘关键事件、角色分配与关键帧截图
└── visualizer.py             # draw_tracks：绘制追踪框与身份标签
```

## 核心契约、配置与产物

- **配置段**（[config.yaml](../../config.yaml)）：`scene.*`（`room_id`、`workstations`、`roi`）、`tracker.detection.*`（`weights`、`pose_model`、`conf_threshold`、`pose_confidence`、`nms_threshold`、`img_size`）与 `supervision.*`。
- **发布事件（`EventTopic`）**：`TRACKER_PROXIMITY`（双人监护距离状态）、`TRACKER_HEADCOUNT`（主控室人数）；内嵌调度期间一并产出 `BEHAVIOR_HAND_RAISED`、`GAZE_*` 与 `IDENTITY_AWAY`。
- **流与产物**：推送 `tracking` 推理数据并写入 `inference:vis_stream:front`；落盘 `{result_dir}/tracker/tracker_key_moments.json`、`tracker_role_info.json` 与 `key_frames/`。

## 生产运维与标定说明

- 新增或变更主控室机位时，使用 [calibrate_anchors.py](../../tools/calibrate_anchors.py) 重新标定 [workstations.json](../../data/workstations.json) 中的角色基准点；
- `load_scene()` 已提升至 [infra/scene_config.py](../../infra/scene_config.py) 为纯几何/文件加载入口，可在无 GPU/YOLO 环境下安全导入与单测。

## 本地验证

```bash
python3 -m unittest tests/test_identity_and_gaze.py -v
```
