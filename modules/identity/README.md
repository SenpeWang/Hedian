# 人员身份与工位监控模块（`modules/identity`）

`modules/identity/` 实现三角色（`LEADER` / `ROAD1` / `ROAD2`）的人脸身份锁定及工位多边形在岗/离岗状态判定。支持**内嵌模式**（默认由 [TrackerModule](../tracker/README.md) 复用同一份跟踪框调用 `IdentityMonitor`）与**独立进程模式**（`IdentityModule` 自带检测与跟踪）；本模块不写入 `front` 视频流。

## 目录

```text
modules/identity/
├── __init__.py          # 延迟导出 IdentityModule / RoleLock / FaceRecognizer / StationMonitor / IdentityStorage
├── identity_module.py   # IdentityModule：独立进程入口（config.identity.embedded=false 时启用）
├── identity_monitor.py  # IdentityMonitor：逐帧人脸锁定与工位离岗核心编排（内嵌/独立共用）
├── face_recognizer.py   # FaceRecognizer / face_distance：InsightFace 特征提取与底库距离计算
├── role_lock.py         # RoleLock：强/弱驻留确认、工位排除法补位与离场释放状态机
├── station_state.py     # StationMonitor：连续离岗防抖状态机（复用 core.geometry.point_in_polygon）
├── storage_identity.py  # IdentityStorage：落盘关键事件、离岗明细与角色快照
└── ort_cuda.py          # preload_cuda_libs / ensure_onnxruntime_cuda：CUDA 运行库进程内预加载补丁
```

## 配置与契约

- **配置段**（[config.yaml](../../config.yaml) `identity.*`）：`embedded`、`away_hold_sec`、`push_interval_sec`、`detection.weights`、`face.*`（`enabled`、`model_name`、`det_size`、`ctx_id`、`min_box_size`、`det_score`、`verify_interval_sec`）、`lock.*`（`spatial_threshold`、`margin`、`grace_sec`、`strong_*`、`weak_*`、`absent_hold_sec`、`elim_frames`、`auto_register_frames`）。
- **发布事件（`EventTopic`）**：`IDENTITY_ROLE`、`IDENTITY_AWAY`（`away_start` / `away_end`，供 [PersonnelStatusRule](../../rules/README.md) 记录工位离岗违规）。
- **落盘产物**：`{result_dir}/identity/` 下的 `identity_key_moments.json`、`identity_away.json`、`identity_role_info.json`。

## 验证

```bash
python3 -m unittest tests/test_identity_and_gaze.py -v
```
