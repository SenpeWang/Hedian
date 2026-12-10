# 多目标跟踪模块（`modules/tracker`）

`modules/tracker/` 负责前置视角（`camFRONT`）的人员检测、多目标跟踪（OC-SORT + ByteTrack）、人员距离与在岗人数统计，并作为前置视角调度中心内嵌驱动 [gaze](../gaze/README.md)、[HandRaiser](../behavior/README.md) 与可选内嵌的 [identity](../identity/README.md)，同时通过 `VisEncoder` 输出带标注的 `front` fMP4 视频流。本模块不包含语音转录或 `camPOP` 手指检测。

## 目录

```text
modules/tracker/
├── __init__.py               # 延迟导出 TrackerModule / ObjectDetector / MultiObjectTracker / TrackerStorage
├── tracker_module.py         # TrackerModule：前置视角主循环与内嵌子模块编排
├── object_detector.py        # ObjectDetector：YOLO 人员检测与姿态关键点提取
├── ocsort_bytetrack.py       # OCSORTByteTracker / Tracklet / OCSORTKalman 跟踪算法
├── multi_object_tracker.py   # MultiObjectTracker / STrack：工位 anchor 身份分配与封装
├── scene_config.py           # SceneConfig / load_scene：加载 data/workstations.json 与 ROI 路径
├── storage_tracker.py        # TrackerStorage：原子落盘关键事件、角色分配与关键帧截图
└── visualizer.py             # draw_tracks：绘制追踪框与身份标签
```

## 入口与用法

```python
from modules.tracker import TrackerModule
from modules.tracker.scene_config import load_scene

scene = load_scene(config_dict, paths.base_dir)
```

主要配置位于根 [config.yaml](../../config.yaml) 的 `scene.*`（`room_id`、`workstations`、`roi`）、`tracker.detection.*` 与 `supervision.*`；工位基准点可使用 [tools/calibrate_anchors.py](../../tools/calibrate_anchors.py) 自动标定。

## 协作契约

- **发布事件（`EventTopic`）**：`TRACKER_PROXIMITY`（`LEADER` 与操作员监护距离状态）、`TRACKER_HEADCOUNT`（主控室人数）；内嵌调度时同时产出 `BEHAVIOR_HAND_RAISED`、`GAZE_*` 与 `IDENTITY_AWAY`（`IDENTITY_ROLE` 仅在独立 `IdentityModule` 进程模式发布）。
- **推理流与视觉流**：推送 `tracking` 推理数据并写入 `inference:vis_stream:front`。
- **落盘产物**：`{result_dir}/tracker/tracker_key_moments.json`、`tracker_role_info.json` 与 `key_frames/`。

## 验证

```bash
python3 -m unittest tests/test_identity_and_gaze.py -v
```
