"""Short-range region tracking between OCR keyframes (normalised cross-correlation).

Only used to carry a *known* region a few frames between two OCR passes. It handles
translation, not scale or rotation; a low match score means "lost" and the caller must
fail closed (hold an opaque mask) instead of trusting a stale position.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from streamguard.core.geometry import Rect


def to_gray(image: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image


@dataclass(slots=True)
class Track:
    rect: Rect
    template: np.ndarray
    score: float = 1.0
    lost: bool = False


class TemplateTracker:
    def __init__(self, min_score: float = 0.55, search_ratio: float = 1.5, min_margin: int = 16):
        self.min_score = min_score
        self.search_ratio = search_ratio
        self.min_margin = min_margin

    def start(self, gray: np.ndarray, rect: Rect) -> Track:
        H, W = gray.shape[:2]
        r = rect.clip(W, H)
        return Track(r, gray[r.to_slices()].copy())

    def step(self, track: Track, gray: np.ndarray) -> Track:
        if track.lost:
            return track
        H, W = gray.shape[:2]
        th, tw = track.template.shape[:2]
        if th < 4 or tw < 4:
            return Track(track.rect, track.template, 0.0, True)
        m = max(self.min_margin, int(track.rect.h * self.search_ratio))
        win = track.rect.pad(m).clip(W, H)
        if win.w < tw or win.h < th:
            return Track(track.rect, track.template, 0.0, True)
        res = cv2.matchTemplate(gray[win.to_slices()], track.template, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(res)
        if not np.isfinite(score) or score < self.min_score:
            return Track(track.rect, track.template, float(score if np.isfinite(score) else 0), True)
        r = Rect(win.x + loc[0], win.y + loc[1], tw, th)
        # Refresh the template on confident matches to follow background changes.
        tpl = gray[r.to_slices()].copy() if score > 0.85 else track.template
        return Track(r, tpl, float(score), False)
