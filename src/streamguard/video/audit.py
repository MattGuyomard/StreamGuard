"""Leak audit: re-read every (or every n-th) protected frame with the OCR and report any
frame where a declared name is still readable. A clean audit only covers what the OCR
can read and the names given; it is not a proof of absence of leaks."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable

import cv2
import numpy as np

from streamguard.ocr.base import OcrBackend
from streamguard.anonymize.aliases import normalize_name
from streamguard.pipeline.static_pipeline import text_matches


def name_readable(texts: list[str], name: str) -> bool:
    """Short names (<= 4 chars) must match a whole word exactly: fuzzy matching would flag
    "Settings" for "Ting". Longer names use the tolerant OCR comparison."""
    if len(name.strip()) <= 4:
        n = normalize_name(name)
        return any(normalize_name(w) == n for t in texts for w in t.split())
    return any(text_matches(t, name) for t in texts)


@dataclass(slots=True)
class AuditResult:
    frames_checked: int = 0
    leaks: list[tuple[int, int]] = field(default_factory=list)  # (frame_id, index of the name)

    @property
    def leaked_frames(self) -> list[int]:
        return sorted({f for f, _ in self.leaks})


def audit_frames(frames, names: list[str], ocr: OcrBackend, step: int = 1,
                 progress: Callable[[int, int], None] | None = None,
                 cancel: Callable[[], bool] | None = None, total: int = 0) -> AuditResult:
    """``frames`` yields (frame_id, image). Names are only compared in memory."""
    res = AuditResult()
    for frame_id, img in frames:
        if cancel and cancel():
            break
        if frame_id % step:
            continue
        read = ocr.detect(np.ascontiguousarray(img))
        texts = [w.text for w in read.words + read.lines]
        for i, name in enumerate(names):
            if name_readable(texts, name):
                res.leaks.append((frame_id, i))
        res.frames_checked += 1
        if progress:
            progress(frame_id + 1, total)
    return res


def iter_video(path: str | os.PathLike[str]):
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    i = 0
    try:
        while True:
            ok, img = cap.read()
            if not ok:
                return
            yield i, img
            i += 1
    finally:
        cap.release()


def read_frame(path: str | os.PathLike[str], index: int) -> np.ndarray | None:
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok, img = cap.read()
        return img if ok else None
    finally:
        cap.release()
