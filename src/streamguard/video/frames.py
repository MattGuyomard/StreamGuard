"""Frames, video sources and sinks.

A ``Frame`` is immutable: its pixels are flagged read-only and its id is assigned by the
source, so a mask computed for frame N can never be silently paired with frame M.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

import cv2
import numpy as np

from streamguard.core.errors import StreamGuardError

VIDEO_EXTENSIONS = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v")


class VideoError(StreamGuardError):
    pass


@dataclass(frozen=True, slots=True)
class Frame:
    frame_id: int
    pts_ms: float  # presentation time from the source (monotonic for files)
    image: np.ndarray

    @staticmethod
    def make(frame_id: int, pts_ms: float, image: np.ndarray) -> "Frame":
        img = np.ascontiguousarray(image)
        img.setflags(write=False)
        return Frame(frame_id, float(pts_ms), img)

    @property
    def size(self) -> tuple[int, int]:
        return (self.image.shape[1], self.image.shape[0])


@dataclass(slots=True)
class VideoInfo:
    width: int
    height: int
    fps: float
    frame_count: int  # as declared by the container; may be approximate


class VideoSource(ABC):
    info: VideoInfo

    @abstractmethod
    def frames(self) -> Iterator[Frame]: ...

    def close(self) -> None:  # pragma: no cover - default no-op
        pass


class ListSource(VideoSource):
    """In-memory source (tests, fixtures)."""

    def __init__(self, images: Iterable[np.ndarray], fps: float = 30.0):
        self._images = list(images)
        h, w = self._images[0].shape[:2] if self._images else (0, 0)
        self.info = VideoInfo(w, h, fps, len(self._images))

    def frames(self) -> Iterator[Frame]:
        step = 1000.0 / self.info.fps
        for i, img in enumerate(self._images):
            yield Frame.make(i, i * step, img)


class VideoFileSource(VideoSource):
    def __init__(self, path: str | os.PathLike[str]):
        p = Path(path)
        if p.suffix.lower() not in VIDEO_EXTENSIONS:
            raise VideoError(f"unsupported video type '{p.suffix}'")
        if not p.is_file():
            raise VideoError("video file not found")
        self._cap = cv2.VideoCapture(str(p), cv2.CAP_FFMPEG)
        if not self._cap.isOpened():
            raise VideoError("video cannot be opened (codec not supported by the bundled FFmpeg?)")
        fps = self._cap.get(cv2.CAP_PROP_FPS) or 0.0
        self.info = VideoInfo(int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                              int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                              fps if fps > 0 else 30.0,
                              int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT)))

    def frames(self) -> Iterator[Frame]:
        i = 0
        last_pts = -1.0
        step = 1000.0 / self.info.fps
        while True:
            ok, img = self._cap.read()
            if not ok or img is None:
                return
            pts = self._cap.get(cv2.CAP_PROP_POS_MSEC)
            if not pts or pts <= last_pts:  # some containers report 0/non-monotonic times
                pts = last_pts + step if last_pts >= 0 else 0.0
            last_pts = pts
            if img.ndim == 2:
                img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
            yield Frame.make(i, pts, img)
            i += 1

    def close(self) -> None:
        self._cap.release()


class VideoSink(ABC):
    @abstractmethod
    def write(self, frame: Frame) -> None: ...

    def close(self) -> None:  # pragma: no cover
        pass


class ListSink(VideoSink):
    def __init__(self):
        self.frames: list[Frame] = []

    def write(self, frame: Frame) -> None:
        self.frames.append(frame)


class VideoFileSink(VideoSink):
    """MP4 (mp4v) writer for protected frames only. Audio is not carried over (OpenCV)."""

    def __init__(self, path: str | os.PathLike[str], fps: float, size: tuple[int, int]):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.size = size
        self._w = cv2.VideoWriter(str(self.path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
        if not self._w.isOpened():
            raise VideoError("cannot create the output video")

    def write(self, frame: Frame) -> None:
        img = frame.image
        if (img.shape[1], img.shape[0]) != self.size:  # resolution change: letterbox, never skip
            img = cv2.resize(img, self.size, interpolation=cv2.INTER_AREA)
        self._w.write(np.ascontiguousarray(img))

    def close(self) -> None:
        self._w.release()
