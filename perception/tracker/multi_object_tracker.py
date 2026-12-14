"""多目标跟踪器：基于 OC-SORT 与 ByteTrack 算法实现人员跟踪与工位身份分配."""

import logging
from typing import Any

import numpy as np

from perception.types import VALID_IDENTITIES, STrack

__all__ = ["MultiObjectTracker", "STrack", "VALID_IDENTITIES", "WORKSTATIONS"]

logger = logging.getLogger("module.tracker")

WORKSTATIONS: dict[str, tuple] = {
    "LEADER": (1049, 398),
    "ROAD1": (1563, 494),
    "ROAD2": (1146, 662),
}


class MultiObjectTracker:
    """多目标跟踪器.

    结合 OC-SORT 与 ByteTrack 双阈值匹配算法，实现连续帧目标跟踪与初始工位身份分配。
    """

    def __init__(
        self,
        workstations: dict[str, tuple] | None = None,
    ) -> None:
        """初始化内部 OC-SORT/ByteTrack 跟踪器与工位身份分配状态.

        Args:
            workstations: 工位基准点 {身份: (x, y)}，按机室从 scene 配置注入；
                None 时使用模块内默认值（单机室兼容）。
        """
        from perception.tracker.ocsort_bytetrack import OCSORTByteTracker

        self.tracker = OCSORTByteTracker(
            track_threshold=0.50,
            match_threshold=0.80,
            track_buffer=30000,
            frame_rate=30,
            min_center_distance=150.0,
            kalman_R=0.05,
            kalman_Q_pos=0.01,
            kalman_Q_vel=0.0001,
            confirm_frames=3,
            max_recover_distance=300.0,
            max_speed_per_frame=10.0,
        )
        self.workstations: dict[str, tuple] = dict(workstations) if workstations else dict(WORKSTATIONS)
        self.frame_id: int = 0
        self.identities_assigned: bool = False
        self.identity_map: dict[str, int] = {}
        self._track_map: dict[int, STrack] = {}
        self.initialized: bool = False
        logger.info("多目标跟踪器初始化完成")

    def assign_identities(self, tracks: list[STrack]) -> None:
        """根据工位基准坐标为跟踪目标分配初始身份 (LEADER, ROAD1, ROAD2).

        Args:
            tracks: 当前帧中的跟踪目标列表.
        """
        if self.identities_assigned or len(tracks) < 2:
            return

        workstations = list(self.workstations.items())
        assigned_track_object_ids: set[int] = set()

        assignments = []
        for identity_name, (workstation_x, workstation_y) in workstations:
            best_track, best_distance = None, float("inf")
            for track in tracks:
                if id(track) in assigned_track_object_ids:
                    continue
                center_x, center_y = track.get_center()
                distance = float(
                    np.linalg.norm(np.array([center_x, center_y]) - np.array([workstation_x, workstation_y]))
                )
                if distance < best_distance:
                    best_distance, best_track = distance, track
            if best_track is not None:
                assignments.append((identity_name, best_track))
                assigned_track_object_ids.add(id(best_track))

        for identity_name, track in assignments:
            track.identity = identity_name
            self.identity_map[identity_name] = track.track_id
            self._track_map[track.track_id] = track

        self.identities_assigned = True
        logger.info(f"工位身份分配完成: {self.identity_map}")

    def track(self, frame: np.ndarray, detections: list[dict[str, Any]]) -> list[STrack]:
        """处理单帧检测结果并更新人员跟踪轨迹.

        Args:
            frame: 当前视频帧.
            detections: 目标检测结果字典列表.

        Returns:
            更新后的 STrack 轨迹实体列表.
        """
        self.frame_id += 1
        self.initialized = True

        high_conf_detections = [detection for detection in detections if detection["confidence"] >= 0.5]
        low_conf_detections = [detection for detection in detections if detection["confidence"] < 0.5]

        raw_tracks = self.tracker.update(high_conf_detections, low_conf_detections)

        tracks: list[STrack] = []
        self._track_map.clear()
        for raw_track in raw_tracks:
            track_id = int(raw_track.track_id)
            bbox = raw_track.bbox
            score = float(raw_track.score)

            assigned_identity = None
            for identity_name, mapped_track_id in self.identity_map.items():
                if mapped_track_id == track_id:
                    assigned_identity = identity_name
                    break

            track = STrack(
                track_id=track_id,
                bbox=bbox,
                score=score,
                identity=assigned_identity,
            )
            tracks.append(track)
            self._track_map[track_id] = track

        return tracks

    def get_track_by_identity(self, identity: str) -> STrack | None:
        """根据身份名称获取对应的跟踪实体.

        Args:
            identity: 身份名称 ('LEADER' | 'ROAD1' | 'ROAD2').

        Returns:
            匹配的 STrack 对象；不存在或未分配时返回 None.
        """
        track_id = self.identity_map.get(identity)
        if track_id is None:
            return None
        return self._track_map.get(track_id)
