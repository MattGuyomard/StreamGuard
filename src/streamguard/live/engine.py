"""Live protection prototype: three decoupled loops, bounded queues, immediate stop.

    capture thread ──► bounded delay queue ──► output (fixed cadence, after ``delay_s``)
          │                                       ▲
          └──► latest frame ──► analysis thread ──┘ detections stamped with the capture time

- Capture never waits for analysis: the analysis thread always takes the newest frame.
- A frame leaves the queue once it is ``delay_s`` old. Its regions are the union of the
  detections of the last analysed frame before it and the first one after it (look-ahead:
  a name read at time t also hides the frames captured just before t), padded for motion.
- Fail closed: if no analysis covers a frame (none before it within ``max_gap_s``, or the
  analysis after it has not arrived when the frame must leave), the frame is replaced by the
  neutral slate, never by the raw image. Errors in any loop stop the engine and blank the
  output. ``stop()`` (or the stop event) ends all loops immediately.
- Regions are masked opaquely in this prototype (alias rendering at live rate is the next
  step). Nothing is written to disk unless the sink does so; no text is logged.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Protocol

import cv2
import numpy as np

from streamguard.core.geometry import Rect
from streamguard.privacy.failsafe import OPAQUE_BGR, safe_slate
from streamguard.video.frames import Frame

log = logging.getLogger(__name__)


class LiveSource(Protocol):
    def read(self) -> np.ndarray | None: ...  # BGR frame, or None when nothing new / ended
    def close(self) -> None: ...


class LiveSink(Protocol):
    def write(self, frame: Frame) -> None: ...
    def close(self) -> None: ...


@dataclass
class LiveStats:
    captured: int = 0
    dropped_queue_full: int = 0
    analysed: int = 0
    emitted: int = 0
    slate_frames: int = 0
    motion_blanked: int = 0  # part of slate_frames: blanked by the motion guard
    masked_regions: int = 0
    analysis_ms: list[float] = field(default_factory=list)
    analysis_age_ms: list[float] = field(default_factory=list)  # capture -> result available
    output_delay_ms: list[float] = field(default_factory=list)  # capture -> written
    errors: list[str] = field(default_factory=list)
    wall_s: float = 0.0

    def summary(self) -> dict:
        def pct(v, q):
            return round(float(np.percentile(v, q)), 1) if v else None

        w = self.wall_s or 1e-9
        return {
            "wall_s": round(self.wall_s, 2), "capture_fps": round(self.captured / w, 2),
            "output_fps": round(self.emitted / w, 2), "analysis_fps": round(self.analysed / w, 2),
            "dropped_queue_full": self.dropped_queue_full, "slate_frames": self.slate_frames,
            "slate_ratio": round(self.slate_frames / max(1, self.emitted), 3), "motion_blanked": self.motion_blanked, "masked_regions": self.masked_regions,
            "analysis_ms_p50_p95": [pct(self.analysis_ms, 50), pct(self.analysis_ms, 95)],
            "analysis_age_ms_p50_p95": [pct(self.analysis_age_ms, 50), pct(self.analysis_age_ms, 95)],
            "output_delay_ms_p50_p95_p99": [pct(self.output_delay_ms, 50), pct(self.output_delay_ms, 95),
                                            pct(self.output_delay_ms, 99)],
            "errors": self.errors[:5],
        }


@dataclass
class _Analysis:
    t: float
    rects: list[Rect]
    thumb: np.ndarray | None = None


def _thumb(img: np.ndarray) -> np.ndarray:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    return cv2.resize(g, (160, 90), interpolation=cv2.INTER_AREA).astype(np.int16)


class LiveEngine:
    def __init__(self, detect: Callable[[Frame], list[Rect]], source: LiveSource, sink: LiveSink,
                 capture_fps: float = 30.0, delay_s: float = 1.5, max_gap_s: float = 1.0,
                 max_queue: int | None = None, clock: Callable[[], float] = time.perf_counter,
                 motion_max: float | None = 6.0):
        """``detect(frame)`` returns the boxes to hide in that frame (it may block)."""
        self.detect = detect
        self.source, self.sink = source, sink
        self.capture_fps = capture_fps
        self.delay_s = delay_s
        self.max_gap_s = max_gap_s
        # Motion guard: an output frame that differs from both analysed neighbours by more than
        # this mean absolute difference (0-255, on a 160x90 thumbnail) is blanked: its regions
        # cannot be trusted (camera turned since the analysis). None disables the guard.
        self.motion_max = motion_max
        self.max_queue = max_queue or int(capture_fps * (delay_s + 0.5)) + 2
        self.clock = clock
        self.stop_event = threading.Event()
        self.stats = LiveStats()
        self._queue: deque[Frame] = deque()
        self._qlock = threading.Lock()
        self._latest: Frame | None = None
        self._latest_lock = threading.Condition()
        self._analyses: deque[_Analysis] = deque(maxlen=256)
        self._alock = threading.Lock()

    # ------------------------------------------------------------------ control
    def stop(self) -> None:
        self.stop_event.set()
        with self._latest_lock:
            self._latest_lock.notify_all()

    def _fail(self, where: str, exc: BaseException) -> None:
        self.stats.errors.append(f"{where}: {exc.__class__.__name__}")
        log.error("live engine %s failed (%s): stopping", where, exc.__class__.__name__)
        self.stop()

    # ------------------------------------------------------------------ loops
    def _capture_loop(self) -> None:
        period = 1.0 / self.capture_fps
        nxt = self.clock()
        fid = 0
        try:
            while not self.stop_event.is_set():
                img = self.source.read()
                now = self.clock()
                if img is None:
                    if getattr(self.source, "ended", False):
                        break
                else:
                    f = Frame.make(fid, now * 1000.0, img)
                    fid += 1
                    self.stats.captured += 1
                    with self._qlock:
                        if len(self._queue) >= self.max_queue:
                            self._queue.popleft()  # oldest unsent frame is dropped, never sent raw
                            self.stats.dropped_queue_full += 1
                        self._queue.append(f)
                    with self._latest_lock:
                        self._latest = f
                        self._latest_lock.notify_all()
                nxt += period
                time.sleep(max(0.0, nxt - self.clock()))
        except Exception as exc:  # noqa: BLE001
            self._fail("capture", exc)

    def _analysis_loop(self) -> None:
        last_id = -1
        try:
            while not self.stop_event.is_set():
                with self._latest_lock:
                    while not self.stop_event.is_set() and (self._latest is None or self._latest.frame_id == last_id):
                        self._latest_lock.wait(0.05)
                    f = self._latest
                if self.stop_event.is_set() or f is None:
                    break
                last_id = f.frame_id
                t0 = self.clock()
                rects = self.detect(f)
                t1 = self.clock()
                with self._alock:
                    self._analyses.append(_Analysis(f.pts_ms / 1000.0, list(rects), _thumb(f.image)))
                self.stats.analysed += 1
                self.stats.analysis_ms.append((t1 - t0) * 1000)
                self.stats.analysis_age_ms.append((t1 - f.pts_ms / 1000.0) * 1000)
        except Exception as exc:  # noqa: BLE001
            self._fail("analysis", exc)

    def _regions_for(self, t: float, final: bool) -> list[Rect] | None:
        """None = not decidable yet (wait); [] after ``final`` with no coverage = slate."""
        with self._alock:
            before = [a for a in self._analyses if a.t <= t]
            after = [a for a in self._analyses if a.t > t]
        prev = before[-1] if before else None
        nxt = after[0] if after else None
        if nxt is None and not final:
            return None
        if prev is None or t - prev.t > self.max_gap_s or nxt is None:
            if prev is not None and nxt is None and prev.t == t:
                return list(prev.rects)  # this very frame was analysed
            return []  # uncovered: caller blanks the frame
        return list(prev.rects) + list(nxt.rects)

    def _compose(self, f: Frame, rects: list[Rect]) -> np.ndarray:
        img = np.array(f.image)
        H, W = img.shape[:2]
        for r in rects:
            p = r.pad(max(4, r.h // 2)).clip(W, H)
            if not p.is_empty:
                img[p.to_slices()] = OPAQUE_BGR
        return img

    def _output_loop(self) -> None:
        try:
            while True:
                stopping = self.stop_event.is_set()
                with self._qlock:
                    head = self._queue[0] if self._queue else None
                if head is None:
                    if stopping:
                        break
                    time.sleep(0.002)
                    continue
                now = self.clock()
                t = head.pts_ms / 1000.0
                due = now - t >= self.delay_s
                if not due and not stopping:
                    time.sleep(min(0.005, self.delay_s - (now - t)))
                    continue
                regions = self._regions_for(t, final=due or stopping)
                if regions is None:
                    time.sleep(0.002)
                    continue
                with self._qlock:
                    if self._queue and self._queue[0] is head:
                        self._queue.popleft()
                    else:
                        continue
                covered = bool(regions) or self._covered_empty(t)
                if covered and self._moved(head, t):
                    covered = False
                    self.stats.motion_blanked += 1
                if covered:
                    out = self._compose(head, regions)
                    self.stats.masked_regions += len(regions)
                else:
                    out = safe_slate(head.size)
                    self.stats.slate_frames += 1
                self.sink.write(Frame.make(head.frame_id, head.pts_ms, out))
                self.stats.emitted += 1
                self.stats.output_delay_ms.append((self.clock() - t) * 1000)
        except Exception as exc:  # noqa: BLE001
            self._fail("output", exc)

    def _moved(self, f: Frame, t: float) -> bool:
        if self.motion_max is None:
            return False
        with self._alock:
            near = [a for a in self._analyses if a.thumb is not None and abs(a.t - t) <= self.max_gap_s]
        if not near:
            return True
        th = _thumb(f.image)
        return min(float(np.mean(np.abs(th - a.thumb))) for a in near) > self.motion_max

    def _covered_empty(self, t: float) -> bool:
        """No region to hide, but analyses on both sides within the gap: a clean frame."""
        with self._alock:
            before = [a for a in self._analyses if a.t <= t]
            after = [a for a in self._analyses if a.t > t]
        return bool(before) and t - before[-1].t <= self.max_gap_s and (bool(after) or before[-1].t == t)

    # ------------------------------------------------------------------ run
    def run(self, duration_s: float | None = None) -> LiveStats:
        t0 = self.clock()
        threads = [threading.Thread(target=self._capture_loop, name="sg-capture", daemon=True),
                   threading.Thread(target=self._analysis_loop, name="sg-analysis", daemon=True),
                   threading.Thread(target=self._output_loop, name="sg-output", daemon=True)]
        for th in threads:
            th.start()
        try:
            while not self.stop_event.is_set():
                if duration_s is not None and self.clock() - t0 >= duration_s:
                    break
                if not threads[0].is_alive():  # source ended
                    break
                time.sleep(0.02)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()
            for th in threads:
                th.join(timeout=30)
            # frames still queued are flushed through the output loop above (stopping=True)
            self.stats.wall_s = self.clock() - t0
            try:
                self.source.close()
            finally:
                self.sink.close()
        return self.stats


# ---------------------------------------------------------------------------------- sources
class ReplaySource:
    """Plays a video file at its real frame rate (as a live source would deliver it)."""

    def __init__(self, path: str, fps: float | None = None):
        self._cap = cv2.VideoCapture(str(path))
        if not self._cap.isOpened():
            raise OSError("cannot open video")
        self.fps = fps or self._cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.ended = False

    def read(self) -> np.ndarray | None:
        ok, img = self._cap.read()
        if not ok:
            self.ended = True
            return None
        return img

    def close(self) -> None:
        self._cap.release()


class ScreenSource:
    """Desktop Duplication capture of one monitor (dxcam, MIT). Reads the screen like OBS
    display capture does: no access to any game process."""

    def __init__(self, output_idx: int | None = None, region: tuple[int, int, int, int] | None = None):
        import dxcam

        self._cam = dxcam.create(output_idx=output_idx, region=region, output_color="BGR")
        self._last: np.ndarray | None = None
        self.ended = False

    def read(self) -> np.ndarray | None:
        img = self._cam.grab()
        if img is None:  # screen unchanged since the last grab: repeat it (constant cadence)
            return None if self._last is None else self._last
        self._last = img
        return img

    def close(self) -> None:
        try:
            self._cam.release()
        except Exception:  # noqa: BLE001
            pass
