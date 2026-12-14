# 人员身份锁定与工位监控（`perception/identity`）

## 定位与职责边界

`perception/identity/` 实现核心操作角色（`LEADER` / `ROAD1` / `ROAD2`）的人脸身份锁定以及基于工位多边形的离岗防抖判定。支持**默认内嵌模式**（由 [TrackerModule](../tracker/README.md) 复用同一检测/跟踪框驱动 `IdentityMonitor`，节省一份检测显存与算力）和**独立进程模式**（`IdentityModule` 自带检测跟踪）；本模块不写入视频流。

## 目录

```text
perception/identity/
├── __init__.py          # 延迟导出 IdentityModule / RoleLock / FaceRecognizer / StationMonitor / IdentityStorage
├── identity_module.py   # IdentityModule：独立进程入口（identity.embedded=false 时启用）
├── identity_monitor.py  # IdentityMonitor：逐帧人脸锁定与离岗核心编排（内嵌/独立共用）
├── face_recognizer.py   # FaceRecognizer / face_distance：InsightFace 特征提取与底库距离计算
├── role_lock.py         # RoleLock：强/弱驻留确认、排除法补位与离场释放状态机
├── station_state.py     # StationMonitor：连续离岗防抖状态机（复用 infra.geometry.point_in_polygon）
├── storage_identity.py  # IdentityStorage：原子落盘关键事件、离岗明细与角色快照
└── ort_cuda.py          # preload_cuda_libs / ensure_onnxruntime_cuda：CUDA 运行库进程内预加载补丁
```

## 核心契约、配置与产物

- **配置段**（[config.yaml](../../config.yaml) `identity.*`）：`embedded`、`away_hold_sec`、`push_interval_sec`、`detection.weights`、`face.*`（`enabled`、`model_name`、`det_size`、`ctx_id`、`min_box_size`、`det_score`、`verify_interval_sec`）、`lock.*`（空间阈值、强/弱驻留、离场保持、淘汰帧数与自动注册窗口）。
- **发布事件**：`IDENTITY_ROLE`（独立进程模式）、`IDENTITY_AWAY`（`away_start` / `away_end`，供 `PersonnelStatusRule` 回填工位离岗违规）。
- **落盘产物**：`{result_dir}/identity/` 下的 `identity_key_moments.json`、`identity_away.json` 与 `identity_role_info.json`。

## 生产运维与扩展约束

- **纯逻辑与推理隔离**：`role_lock.py` 与 `station_state.py` 严禁引入 `torch`/`cv2`/`insightface`，确保状态机可在离线单测下完整覆盖。
- **CUDA 运行库兼容**：启用 ONNX Runtime GPU 推理时由 `ort_cuda.py` 在进程启动阶段预加载共享库，避免驱动路径差异导致降级 CPU。

## 本地验证

```bash
python3 -m unittest tests/test_identity_and_gaze.py -v
```
