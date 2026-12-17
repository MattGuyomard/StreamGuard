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
    def __init__(self, min_score: float = 0.55, search_ratio: float = 4.0, min_margin: int = 16):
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


@dataclass(slots=True)
class PlanarTrack:
    rects: list[Rect]  # current boxes of the group
    H: np.ndarray  # 3x3 homography from the start frame to the current frame
    points: np.ndarray  # tracked points in the current frame (N,1,2) float32
    origin: np.ndarray  # the same points in the start frame
    lost: bool = False
    inliers: int = 0


class PlanarTracker:
    """Follow a group of texts lying on one support (HUD panel, 3D billboard) with a
    homography: corners/texture points are tracked with pyramidal Lucas-Kanade, each point
    validated forward-backward, and a RANSAC homography maps the start boxes to the current
    frame (translation, scale, rotation and perspective). Too few consistent points, a
    degenerate homography or a large forward-backward error means "lost": the caller fails
    closed."""

    def __init__(self, max_points: int = 200, fb_max_px: float = 1.0, min_inliers: int = 10,
                 min_inlier_ratio: float = 0.6, ransac_px: float = 2.0):
        self.max_points = max_points
        self.fb_max = fb_max_px
        self.min_inliers = min_inliers
        self.min_ratio = min_inlier_ratio
        self.ransac_px = ransac_px
        self.lk = dict(winSize=(21, 21), maxLevel=3,
                       criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01))

    def start(self, gray: np.ndarray, rects: list[Rect]) -> PlanarTrack:
        Hh, Ww = gray.shape[:2]
        u = rects[0]
        for r in rects[1:]:
            u = u.union(r)
        m = max(8, int(max(r.h for r in rects) * 1.5))
        region = u.pad(m).clip(Ww, Hh)
        mask = np.zeros_like(gray)
        mask[region.to_slices()] = 255
        pts = cv2.goodFeaturesToTrack(gray, self.max_points, 0.01, 4, mask=mask, blockSize=5)
        if pts is None or len(pts) < self.min_inliers:
            return PlanarTrack(list(rects), np.eye(3), np.empty((0, 1, 2), np.float32),
                               np.empty((0, 1, 2), np.float32), lost=True)
        pts = pts.astype(np.float32)
        return PlanarTrack(list(rects), np.eye(3), pts, pts.copy())

    def step(self, track: PlanarTrack, prev_gray: np.ndarray, gray: np.ndarray,
             start_rects: list[Rect]) -> PlanarTrack:
        if track.lost or len(track.points) < self.min_inliers:
            return PlanarTrack(track.rects, track.H, track.points, track.origin, True)
        nxt, st, _ = cv2.calcOpticalFlowPyrLK(prev_gray, gray, track.points, None, **self.lk)
        back, st2, _ = cv2.calcOpticalFlowPyrLK(gray, prev_gray, nxt, None, **self.lk)
        fb = np.linalg.norm((track.points - back).reshape(-1, 2), axis=1)
        good = (st.ravel() == 1) & (st2.ravel() == 1) & (fb < self.fb_max)
        if good.sum() < self.min_inliers:
            return PlanarTrack(track.rects, track.H, track.points, track.origin, True)
        src, dst = track.origin[good], nxt[good]
        Hm, inl = cv2.findHomography(src, dst, cv2.RANSAC, self.ransac_px)
        if Hm is None or inl is None:
            return PlanarTrack(track.rects, track.H, track.points, track.origin, True)
        n_in = int(inl.sum())
        a = Hm[:2, :2]
        det = float(np.linalg.det(a))
        if n_in < self.min_inliers or n_in < self.min_ratio * good.sum() or not 0.4 < det < 2.5 \
                or abs(Hm[2, 0]) > 2e-3 or abs(Hm[2, 1]) > 2e-3:
            return PlanarTrack(track.rects, track.H, track.points, track.origin, True)
        keep = inl.ravel().astype(bool)
        rects = []
        for r in start_rects:
            c = np.float32([[r.x, r.y], [r.x2, r.y], [r.x2, r.y2], [r.x, r.y2]]).reshape(-1, 1, 2)
            q = cv2.perspectiveTransform(c, Hm).reshape(-1, 2)
            x0, y0 = np.floor(q.min(axis=0)).astype(int)
            x1, y1 = np.ceil(q.max(axis=0)).astype(int)
            rects.append(Rect(int(x0), int(y0), max(1, int(x1 - x0)), max(1, int(y1 - y0))))
        return PlanarTrack(rects, Hm, dst[keep].reshape(-1, 1, 2), src[keep].reshape(-1, 1, 2), False, n_in)
