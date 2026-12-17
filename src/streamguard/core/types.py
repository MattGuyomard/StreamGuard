"""Engine data types. Nothing here touches the disk or the network."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from enum import Enum

from .geometry import Polygon, Rect, polygon_angle_deg


class RegionSource(str, Enum):
    OCR = "ocr"
    MANUAL = "manual"


class RegionLevel(str, Enum):
    WORD = "word"
    LINE = "line"
    MANUAL = "manual"


_ids = itertools.count(1)


def new_region_id(prefix: str = "r") -> str:
    return f"{prefix}{next(_ids):05d}"


@dataclass(slots=True)
class TextRegion:
    """A candidate zone of the frame. ``text`` is None for manual zones with unknown content.

    ``text`` may contain a real player name: it lives in memory only and must never be logged.
    """

    id: str
    polygon: Polygon
    text: str | None
    confidence: float
    source: RegionSource
    level: RegionLevel
    line_id: str | None = None

    @property
    def rect(self) -> Rect:
        return Rect.from_points(self.polygon)

    @property
    def angle_deg(self) -> float:
        return polygon_angle_deg(self.polygon)

    @staticmethod
    def manual(rect: Rect) -> "TextRegion":
        return TextRegion(
            id=new_region_id("m"),
            polygon=rect.as_polygon(),
            text=None,
            confidence=1.0,
            source=RegionSource.MANUAL,
            level=RegionLevel.MANUAL,
        )


@dataclass(slots=True)
class OcrResult:
    backend: str
    image_size: tuple[int, int]  # (width, height)
    words: list[TextRegion] = field(default_factory=list)
    lines: list[TextRegion] = field(default_factory=list)
    elapsed_ms: float = 0.0
    weak: list["Rect"] = field(default_factory=list)  # text boxes found but read below min confidence
