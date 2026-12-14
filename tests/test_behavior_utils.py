"""行为几何工具、姿态滤波器与指向手势单元测试."""

from __future__ import annotations

import math
import unittest

import numpy as np

from perception.behavior.behavior_utils import (
    PoseEMAFilter,
    PoseTools,
    angle_at,
    bbox_containment_ratio,
    bbox_iou,
    bbox_polygon_overlap_ratio,
    bbox_to_polygon_distance,
    finger_angles,
    judge_pointing,
    point_in_polygon,
    point_to_polygon_distance,
    point_to_segment_distance,
)


def _make_pointing_landmarks(pinch: bool = False) -> np.ndarray:
    """构造 21 点手部关键点骨架（食指伸直，中/无名/小指弯曲）."""
    pts = np.zeros((21, 2), dtype=np.float32)
    pts[0] = (0.0, 0.0)
    pts[1] = (-2.0, 1.0)
    pts[2] = (-3.0, 3.0)
    pts[3] = (-4.0, 5.0)
    pts[4] = (0.0, 19.0) if pinch else (-5.0, 7.0)

    pts[5] = (0.0, 10.0)
    pts[6] = (0.0, 14.0)
    pts[7] = (0.0, 18.0)
    pts[8] = (0.0, 22.0)

    for mcp, pip, dip, tip, finger_x in (
        (9, 10, 11, 12, 3.0),
        (13, 14, 15, 16, 6.0),
        (17, 18, 19, 20, 9.0),
    ):
        pts[mcp] = (finger_x, 10.0)
        pts[pip] = (finger_x, 14.0)
        pts[dip] = (finger_x, 10.0)
        pts[tip] = (finger_x, 7.0)
    return pts


class TestGeometryAndBoxes(unittest.TestCase):
    """几何距离、IoU 与包含比单元测试."""

    def test_point_and_polygon_distances(self) -> None:
        """点到线段/多边形距离及共享 point_in_polygon 复用验证."""
        from infra.geometry import point_in_polygon as infra_pip

        self.assertIs(point_in_polygon, infra_pip)
        self.assertAlmostEqual(point_to_segment_distance((5.0, 3.0), (0.0, 0.0), (10.0, 0.0)), 3.0)
        self.assertAlmostEqual(point_to_segment_distance((3.0, 4.0), (0.0, 0.0), (0.0, 0.0)), 5.0)

        poly = np.array([(0, 0), (10, 0), (10, 10), (0, 10)], dtype=np.float32)
        self.assertEqual(point_to_polygon_distance((5.0, 5.0), poly), 0.0)
        self.assertAlmostEqual(point_to_polygon_distance((14.0, 5.0), poly), 4.0)
        self.assertEqual(bbox_to_polygon_distance([2, 2, 8, 8], poly), 0.0)
        self.assertGreater(bbox_polygon_overlap_ratio([2, 2, 8, 8], poly), 0.9)

    def test_bbox_iou_and_containment(self) -> None:
        """IoU 与被包含比边界测试."""
        self.assertAlmostEqual(bbox_iou([0, 0, 10, 10], [0, 0, 10, 10]), 1.0)
        self.assertAlmostEqual(bbox_iou([0, 0, 10, 10], [20, 20, 30, 30]), 0.0)
        self.assertAlmostEqual(bbox_containment_ratio([2, 2, 8, 8], [0, 0, 10, 10]), 1.0)
        self.assertAlmostEqual(bbox_containment_ratio([0, 0, 0, 0], [0, 0, 10, 10]), 0.0)


class TestPoseAndPointing(unittest.TestCase):
    """姿态工具与指向手势判定测试."""

    def test_pose_tools_and_ema_filter(self) -> None:
        """角度计算与 EMA 关键点平滑状态管理."""
        self.assertAlmostEqual(PoseTools.calc_angle((1.0, 0.0), (0.0, 0.0), (0.0, 1.0)), 90.0)
        self.assertIsNone(PoseTools.calc_angle((0.0, 0.0), (0.0, 0.0), (1.0, 0.0)))

        ema = PoseEMAFilter(alpha=0.5)
        kpts1 = np.ones((17, 3), dtype=np.float32)
        kpts2 = np.full((17, 3), 3.0, dtype=np.float32)
        np.testing.assert_allclose(ema.update(1, kpts1), kpts1)
        smoothed = ema.update(1, kpts2)
        np.testing.assert_allclose(smoothed[:, :2], 2.0)
        np.testing.assert_allclose(smoothed[:, 2], 3.0)
        ema.remove(1)
        ema.clear()

    def test_angle_and_judge_pointing(self) -> None:
        """指向手势对伸直食指返回 True, 对捏握返回 False."""
        self.assertAlmostEqual(
            angle_at(np.array([1.0, 0.0]), np.array([0.0, 0.0]), np.array([0.0, 1.0])),
            math.degrees(math.pi / 2),
            places=4,
        )
        pointing_pts = _make_pointing_landmarks(pinch=False)
        angles = finger_angles(pointing_pts)
        self.assertGreater(angles["index"], 170.0)
        self.assertLess(angles["ring"], 90.0)
        is_pointing, info = judge_pointing(pointing_pts)
        self.assertTrue(is_pointing, msg=str(info))

        pinch_pts = _make_pointing_landmarks(pinch=True)
        is_pinch_pointing, _ = judge_pointing(pinch_pts)
        self.assertFalse(is_pinch_pointing)


if __name__ == "__main__":
    unittest.main()
