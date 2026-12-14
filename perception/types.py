"""感知层共享领域数据类型（无 CV/GPU 重依赖）."""

from __future__ import annotations

from typing import Any

import numpy as np

VALID_IDENTITIES: set[str] = {"LEADER", "ROAD1", "ROAD2"}


class STrack:
    """单个跟踪目标轨迹实体类.

    封装单个人员的全局跟踪 ID、分配身份、边界框坐标与置信度。
    """

    def __init__(
        self,
        track_id: int,
        bbox: np.ndarray,
        score: float,
        identity: str | None = None,
    ) -> None:
        """初始化跟踪目标实体.

        Args:
            track_id: 全局唯一跟踪目标 ID.
            bbox: 边界框坐标 [x_min, y_min, x_max, y_max].
            score: 目标检测或跟踪置信度得分.
            identity: 人员身份，仅限 'LEADER'|'ROAD1'|'ROAD2'|None.
        """
        self.track_id: int = int(track_id)
        self.bbox: np.ndarray = np.array(bbox, dtype=float)
        self.score: float = float(score)
        self._identity: str | None = identity if identity in VALID_IDENTITIES else None

    @property
    def identity(self) -> str | None:
        """获取目标人员身份 (LEADER | ROAD1 | ROAD2 | None).

        Returns:
            当前分配的身份名称；未分配或非法时返回 None.
        """
        return self._identity

    @identity.setter
    def identity(self, identity: str | None) -> None:
        """设置目标人员身份，非法值自动置为 None.

        Args:
            identity: 待设置的身份字符串.
        """
        self._identity = identity if identity in VALID_IDENTITIES else None

    def get_center(self) -> np.ndarray:
        """计算并获取目标中心点坐标 [center_x, center_y].

        Returns:
            中心点坐标一维数组 (2,).
        """
        return np.array(
            [
                (self.bbox[0] + self.bbox[2]) / 2.0,
                (self.bbox[1] + self.bbox[3]) / 2.0,
            ]
        )

    def to_dict(self) -> dict[str, Any]:
        """将实体序列化为标准化字典结构.

        Returns:
            包含 track_id, identity, bbox, score, center 的字典.
        """
        center_x, center_y = self.get_center()
        return {
            "track_id": self.track_id,
            "identity": self.identity,
            "bbox": [round(float(coord), 1) for coord in self.bbox],
            "score": round(self.score, 3),
            "center": [round(float(center_x), 1), round(float(center_y), 1)],
        }
