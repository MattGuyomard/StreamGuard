"""Text presence only. Detection and recognition own distinct ONNX sessions."""
from __future__ import annotations

from contextlib import nullcontext
from copy import copy
import math

import cv2
import numpy as np

from streamguard.core.geometry import Rect


def stroke_proposals(image):
    """Separate thin, high-contrast strokes from long lines that merge Sobel components."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    kernel = np.ones((7, 7), np.uint8)
    bright = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel)
    dark = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, kernel)
    mask = cv2.threshold(cv2.max(bright, dark), 110, 255, cv2.THRESH_BINARY)[1]
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel[:1])
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    x, y, w, h, area = stats[1:].T
    keep = (h >= 6) & (h <= 36) & (w >= 2*h) & (w <= 16*h) & (area >= .48*w*h)
    return [Rect(int(a), int(b), int(c), int(d)) for a, b, c, d, _ in stats[1:][keep]]


def local_proposals(image: np.ndarray) -> list[Rect]:
    """Cheap supplemental text-like strokes. Never used to certify an empty frame."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.convertScaleAbs(cv2.Sobel(gray, cv2.CV_16S, 1, 0, ksize=3))
    mask = cv2.threshold(edges, 155, 255, cv2.THRESH_BINARY)[1]
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 9), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    return [Rect(int(x), int(y), int(w), int(h)) for x, y, w, h, area in stats[1:]
            if 7 <= h <= 55 and 2*h <= w <= 19*h and area >= .39*w*h]


def change_rois(previous, image, limit=2):
    """Rank changed text clusters for supplemental high-resolution detection."""
    if previous is None or previous.shape != image.shape:
        return []
    diff = cv2.absdiff(cv2.cvtColor(previous, cv2.COLOR_BGR2GRAY),
                       cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))
    h, w = diff.shape
    rois = []
    for r in sorted(local_proposals(image), key=lambda r: r.area, reverse=True):
        if cv2.countNonZero(cv2.threshold(diff[r.to_slices()], 12, 255, cv2.THRESH_BINARY)[1]) < r.area*.04:
            continue
        x, y = r.center
        win = Rect(int(x)-256, int(y)-144, 512, 288).clip(w, h)
        if not any(o.intersection(win).area > win.area*.3 for o in rois):
            rois.append(win)
            if len(rois) >= limit:
                break
    return rois


class PresenceDetector:
    """Single-owner detector. Resize explicitly, bypass RapidOCR's minimum-side upscale."""
    def __init__(self, backend):
        backend.warmup()
        self._owner = backend  # keep all provider resources alive, including on split CPU/GPU paths
        self.gate = backend._lock if backend.device == "directml" else nullcontext()
        self.model = copy(backend._engine.text_det)
        self.model.limit_side_len = 32
        self.calls = 0
        # Derive the exact float32 normalisation for each possible BGR byte from the
        # selected model. Preserve channel order and rounding even for asymmetric means.
        ramp = np.repeat(np.arange(256, dtype=np.uint8)[:, None, None], 3, axis=2)
        self.lut = self.model.get_preprocess().normalize(ramp)
        self.buffer = None

    def tensor(self, data):
        h, w = data.shape[:2]
        if self.buffer is None or self.buffer.shape[2:] != (h, w):
            self.buffer = np.empty((1, 3, h, w), np.float32)
        for k in range(3):
            cv2.LUT(cv2.extractChannel(data, k), self.lut[:, 0, k].copy(), dst=self.buffer[0, k])
        return self.buffer

    def detect(self, image, width):
        h, w = image.shape[:2]
        tw = max(32, round(width / 32) * 32)
        th = max(32, round(h * tw / w / 32) * 32)
        data = cv2.resize(image, (tw, th), interpolation=cv2.INTER_LINEAR)
        self.calls += 1
        tensor = self.tensor(data)
        with self.gate:
            predictions = self.model.session(tensor)
        boxes, _ = self.model.postprocess_op(predictions, (th, tw))
        if len(boxes):
            boxes = self.model.sorted_boxes(boxes)
        out = []
        if boxes is not None:
            for polygon in boxes:
                x, y = polygon.min(axis=0)
                right, bottom = polygon.max(axis=0)
                x, y = math.floor(x*w/tw), math.floor(y*h/th)
                r = Rect(x, y, math.ceil(right*w/tw)-x, math.ceil(bottom*h/th)-y).clip(w, h)
                if not r.is_empty:
                    out.append(r)
        return out

    def scan(self, image, width, mode="single", previous=None):
        boxes = self.detect(image, width)
        if mode == "multi":
            boxes.extend(self.detect(image, 1920))
        elif mode == "dynamic":
            for win in change_rois(previous, image):
                boxes.extend(Rect(b.x+win.x, b.y+win.y, b.w, b.h)
                             for b in self.detect(image[win.to_slices()], 768))
        elif mode == "hybrid":
            boxes.extend(local_proposals(image))
        return list(dict.fromkeys(boxes))
