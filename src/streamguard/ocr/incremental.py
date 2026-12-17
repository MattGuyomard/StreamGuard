"""Incremental OCR: text presence every keyframe, recognition only where the text changed.

A keyframe runs the detection model alone on the whole frame (where is text?). Each detected
line box is compared with the previous read frame at the same place (global camera shift
estimated by phase correlation, then a local search of a few pixels): if the pixels are the
same text (normalised correlation >= ``ncc_min``) and the previous read had words there, those
words are reused, moved by the measured shift. Every other box (new, changed, moving in
perspective, or never read) is recognised again on a crop, enlarged 2x when the text is small.
A full read (detection + recognition of the whole frame) runs on the first frame, after
``reset()`` (cut), every ``refresh_every`` reads, and when most of the frame changed.

Privacy: a box is only reused when its pixels match a box that was read; any doubt sends it
to recognition. New text is found by detection on every keyframe, independently of
recognition (D044).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import cv2
import numpy as np

from streamguard.core.geometry import Rect
from streamguard.core.profiling import PROFILER

Word = tuple[str, Rect]


@dataclass
class IncrementalStats:
    reads: int = 0
    full_reads: int = 0
    boxes: int = 0
    reused_boxes: int = 0
    recognised_crops: int = 0
    history: deque = field(default_factory=lambda: deque(maxlen=1024))  # per read: (mode, boxes, reused, crops)


class IncrementalReader:
    def __init__(self, backend, full_read, refresh_every: int = 8, ncc_min: float = 0.95,
                 search_px: int = 4, max_changed_area: float = 0.45, small_h: int = 16,
                 max_changed_boxes: int = 6, max_changed_ratio: float = 0.3):
        """``backend`` must offer ``detect_boxes`` and ``detect``; ``full_read(image)`` returns
        the words of a full read (the caller's usual path, small-text refinement included)."""
        self.backend = backend
        self.full_read = full_read
        self.refresh_every = refresh_every
        self.ncc_min = ncc_min
        self.search_px = search_px
        self.max_changed_area = max_changed_area
        self.small_h = small_h
        self.max_changed_boxes = max_changed_boxes
        self.max_changed_ratio = max_changed_ratio
        self.stats = IncrementalStats()
        self.reset()

    @staticmethod
    def supported(backend) -> bool:
        return callable(getattr(backend, "detect_boxes", None))

    def reset(self) -> None:
        self._prev_gray: np.ndarray | None = None
        self._prev_words: list[Word] = []
        self._since_full = 0

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _gray(image: np.ndarray) -> np.ndarray:
        return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    @staticmethod
    def _global_shift(prev: np.ndarray, cur: np.ndarray) -> tuple[int, int]:
        f = 4
        a = cv2.resize(prev, None, fx=1 / f, fy=1 / f, interpolation=cv2.INTER_AREA).astype(np.float32)
        b = cv2.resize(cur, None, fx=1 / f, fy=1 / f, interpolation=cv2.INTER_AREA).astype(np.float32)
        (dx, dy), resp = cv2.phaseCorrelate(a, b)
        if resp < 0.1:
            return 0, 0
        return int(round(dx * f)), int(round(dy * f))

    def _match(self, cur: np.ndarray, box: Rect, shift: tuple[int, int]) -> tuple[int, int] | None:
        """Offset (dx, dy) such that ``box`` in ``cur`` equals ``box - (dx, dy)`` in the previous
        frame, or None if the content changed."""
        H, W = cur.shape[:2]
        b = box.clip(W, H)
        if b.w < 4 or b.h < 4:
            return None
        s = self.search_px
        px = Rect(b.x - shift[0] - s, b.y - shift[1] - s, b.w + 2 * s, b.h + 2 * s).clip(W, H)
        if px.w < b.w or px.h < b.h:
            return None
        tpl = cur[b.to_slices()]
        if float(tpl.std()) < 4.0:  # flat patch: nothing to compare, recognise it
            return None
        res = cv2.matchTemplate(self._prev_gray[px.to_slices()], tpl, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(res)
        if not np.isfinite(score) or score < self.ncc_min:
            return None
        return b.x - (px.x + loc[0]), b.y - (px.y + loc[1])

    # ------------------------------------------------------------------ read
    def read(self, image: np.ndarray) -> list[Word]:
        H, W = image.shape[:2]
        gray = self._gray(image)
        self.stats.reads += 1
        full = (self._prev_gray is None or self._prev_gray.shape != gray.shape
                or self._since_full + 1 >= self.refresh_every)
        if not full:
            with PROFILER.stage("kf.det_only"):
                boxes = self.backend.detect_boxes(image)
            with PROFILER.stage("kf.reuse_match"):
                shift = self._global_shift(self._prev_gray, gray)
                reused: list[Word] = []
                changed: list[Rect] = []
                for b in boxes:
                    off = self._match(gray, b, shift)
                    inside = []
                    if off is not None:
                        pb = Rect(b.x - off[0], b.y - off[1], b.w, b.h)
                        inside = [(t, r) for t, r in self._prev_words
                                  if pb.x <= r.x + r.w / 2 < pb.x2 and pb.y <= r.y + r.h / 2 < pb.y2]
                    if inside:
                        reused += [(t, Rect(r.x + off[0], r.y + off[1], r.w, r.h)) for t, r in inside]
                    else:
                        changed.append(b)
            changed_area = sum(b.area for b in changed)
            # Most lines changed (camera turning, menu opening): one full read is cheaper and
            # reads better than many crops.
            if (changed_area > self.max_changed_area * W * H
                    or len(changed) > max(self.max_changed_boxes, self.max_changed_ratio * len(boxes))):
                full = True
            else:
                words = self._recognise(image, changed, reused)
                self.stats.boxes += len(boxes)
                self.stats.reused_boxes += len(boxes) - len(changed)
                self.stats.history.append(("inc", len(boxes), len(boxes) - len(changed), len(changed)))
                self._since_full += 1
        if full:
            words = self.full_read(image)
            self.stats.full_reads += 1
            self.stats.history.append(("full", 0, 0, 0))
            self._since_full = 0
        self._prev_gray, self._prev_words = gray, list(words)
        return words

    def _recognise(self, image: np.ndarray, changed: list[Rect], reused: list[Word]) -> list[Word]:
        H, W = image.shape[:2]
        if hasattr(self.backend, "recognize_lines") and changed:
            crops = [image[b.pad(2).clip(W, H).to_slices()] for b in changed]
            lines = self.backend.recognize_lines(crops)
            self.stats.recognised_crops += len(crops)
            if any(not t or score < .9 or len(t.split()) > 1 for t, score in lines):
                return self.full_read(image)
            return reused + [(t, b) for b, (t, _) in zip(changed, lines, strict=True)]
        crops: list[Rect] = []
        for b in changed:
            win = b.pad(max(6, b.h // 2)).clip(W, H)
            for i, c in enumerate(crops):
                if not c.intersection(win).is_empty:
                    crops[i] = c.union(win)
                    break
            else:
                crops.append(win)
        # merging can create new overlaps
        merged = True
        while merged:
            merged = False
            for i in range(len(crops)):
                for j in range(i + 1, len(crops)):
                    if not crops[i].intersection(crops[j]).is_empty:
                        crops[i] = crops[i].union(crops.pop(j))
                        merged = True
                        break
                if merged:
                    break
        words: list[Word] = [(t, r) for t, r in reused
                             if not any(c.x <= r.x + r.w / 2 < c.x2 and c.y <= r.y + r.h / 2 < c.y2 for c in crops)]
        with PROFILER.stage("kf.rec_changed"):
            for c in crops:
                hs = [b.h for b in changed if not c.intersection(b).is_empty]
                scale = 2.0 if hs and float(np.median(hs)) < self.small_h else 1.0
                crop = np.ascontiguousarray(image[c.to_slices()])
                if scale != 1.0:
                    crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
                res = self.backend.detect(crop)
                self.stats.recognised_crops += 1
                for w in res.words:
                    r = w.rect
                    words.append((w.text, Rect(c.x + int(r.x / scale), c.y + int(r.y / scale),
                                               max(1, int(round(r.w / scale))), max(1, int(round(r.h / scale))))))
        return words
