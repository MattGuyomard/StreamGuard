"""Small geometry helpers shared by the engine (pixel coordinates, origin top-left)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Sequence

Point = tuple[float, float]
Polygon = tuple[Point, ...]


@dataclass(frozen=True, slots=True)
class Rect:
    """Axis-aligned integer rectangle. ``w``/``h`` are always >= 0."""

    x: int
    y: int
    w: int
    h: int

    @property
    def x2(self) -> int:
        return self.x + self.w

    @property
    def y2(self) -> int:
        return self.y + self.h

    @property
    def area(self) -> int:
        return self.w * self.h

    @property
    def is_empty(self) -> bool:
        return self.w <= 0 or self.h <= 0

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2.0, self.y + self.h / 2.0)

    @staticmethod
    def from_points(points: Iterable[Sequence[float]]) -> "Rect":
        pts = list(points)
        if not pts:
            return Rect(0, 0, 0, 0)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x0, y0 = math.floor(min(xs)), math.floor(min(ys))
        x1, y1 = math.ceil(max(xs)), math.ceil(max(ys))
        return Rect(int(x0), int(y0), int(max(0, x1 - x0)), int(max(0, y1 - y0)))

    def pad(self, px: int, py: int | None = None) -> "Rect":
        py = px if py is None else py
        return Rect(self.x - px, self.y - py, self.w + 2 * px, self.h + 2 * py)

    def clip(self, width: int, height: int) -> "Rect":
        x0 = min(max(self.x, 0), width)
        y0 = min(max(self.y, 0), height)
        x1 = min(max(self.x2, 0), width)
        y1 = min(max(self.y2, 0), height)
        return Rect(x0, y0, max(0, x1 - x0), max(0, y1 - y0))

    def union(self, other: "Rect") -> "Rect":
        if self.is_empty:
            return other
        if other.is_empty:
            return self
        x0, y0 = min(self.x, other.x), min(self.y, other.y)
        x1, y1 = max(self.x2, other.x2), max(self.y2, other.y2)
        return Rect(x0, y0, x1 - x0, y1 - y0)

    def intersection(self, other: "Rect") -> "Rect":
        x0, y0 = max(self.x, other.x), max(self.y, other.y)
        x1, y1 = min(self.x2, other.x2), min(self.y2, other.y2)
        return Rect(x0, y0, max(0, x1 - x0), max(0, y1 - y0))

    def contains_point(self, x: float, y: float) -> bool:
        return self.x <= x < self.x2 and self.y <= y < self.y2

    def to_slices(self) -> tuple[slice, slice]:
        return slice(self.y, self.y2), slice(self.x, self.x2)

    def as_polygon(self) -> Polygon:
        return (
            (float(self.x), float(self.y)),
            (float(self.x2), float(self.y)),
            (float(self.x2), float(self.y2)),
            (float(self.x), float(self.y2)),
        )


def polygon_angle_deg(polygon: Sequence[Sequence[float]]) -> float:
    """Angle of the top edge (p0 -> p1) in degrees, positive = clockwise on screen."""
    if len(polygon) < 2:
        return 0.0
    (x0, y0), (x1, y1) = polygon[0][:2], polygon[1][:2]
    if x1 == x0 and y1 == y0:
        return 0.0
    return math.degrees(math.atan2(y1 - y0, x1 - x0))
