"""纯标准库几何工具."""

from __future__ import annotations

from collections.abc import Sequence

Point = tuple[float, float]
Polygon = Sequence[Point]


def point_in_polygon(point: Point, polygon: Polygon | None) -> bool:
    """射线法判断点是否在多边形内.

    Args:
        point: 待判定点 (x, y).
        polygon: 多边形顶点序列或二维坐标数组, 至少 3 个顶点.

    Returns:
        点位于多边形内返回 True, 否则返回 False.
    """
    if polygon is None or len(polygon) < 3:
        return False
    point_x, point_y = point
    inside = False
    vertex_count = len(polygon)
    for idx in range(vertex_count):
        x1, y1 = polygon[idx]
        x2, y2 = polygon[(idx + 1) % vertex_count]
        if (y1 > point_y) != (y2 > point_y):
            x_cross = (x2 - x1) * (point_y - y1) / (y2 - y1) + x1
            if point_x < x_cross:
                inside = not inside
    return inside
