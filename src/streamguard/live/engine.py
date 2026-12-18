"""Bounded capture, latest-only analysis and deadline-based protected output."""
from __future__ import annotations

import logging
import math
import os
import threading
import time
from collections import Counter, deque
from dataclasses import dataclass, field, replace
from typing import Callable, Protocol

import cv2
import numpy as np

from streamguard.live.coverage import Analysis, RegionState, State, base, decide, compose, geometry_key, motion_key
from streamguard.core.geometry import Rect
from streamguard.core.profiling import PROFILER
from streamguard.privacy.failsafe import safe_slate
from streamguard.system.hardware import process_vram_bytes
from streamguard.video.protector import _peak_working_set_mb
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
    reasons: Counter = field(default_factory=Counter)
    events: Counter = field(default_factory=Counter)
    trace: deque = field(default_factory=lambda: deque(maxlen=4096))

    def block(self, fid, reason):
        self.reasons[reason] += 1
        self.trace.append((fid, reason))
        self.slate_frames += 1

    captured: int = 0
    dropped_queue_full: int = 0
    analysed: int = 0
    emitted: int = 0
    slate_frames: int = 0
    motion_blanked: int = 0  # part of slate_frames: blanked by the motion guard
    masked_regions: int = 0
    analysis_ms: deque[float] = field(default_factory=lambda: deque(maxlen=4096))
    analysis_age_ms: deque[float] = field(default_factory=lambda: deque(maxlen=4096))  # capture -> result available
    output_delay_ms: deque[float] = field(default_factory=lambda: deque(maxlen=4096))  # capture -> written
    errors: list[str] = field(default_factory=list)
    wall_s: float = 0.0
    replaced: int = 0
    peak_queue_bytes: int = 0
    expired: int = 0
    peak_vram_bytes: int | None = None

    def summary(self) -> dict:
        def pct(v, q):
            return round(float(np.percentile(v, q)), 1) if v else None

        w = self.wall_s or 1e-9
        return {
            "slate_reasons": dict(self.reasons), "local_events": dict(self.events),
            "wall_s": round(self.wall_s, 2), "capture_fps": round(self.captured / w, 2),
            "output_fps": round(self.emitted / w, 2), "analysis_fps": round(self.analysed / w, 2),
            "dropped_queue_full": self.dropped_queue_full, "slate_frames": self.slate_frames,
            "slate_ratio": round(self.slate_frames / max(1, self.emitted), 3), "motion_blanked": self.motion_blanked, "masked_regions": self.masked_regions,
            "analysis_ms_p50_p95": [pct(self.analysis_ms, 50), pct(self.analysis_ms, 95)],
            "analysis_age_ms_p50_p95": [pct(self.analysis_age_ms, 50), pct(self.analysis_age_ms, 95)],
            "output_delay_ms_p50_p95_p99": [pct(self.output_delay_ms, 50), pct(self.output_delay_ms, 95),
                                            pct(self.output_delay_ms, 99)],
            "errors": self.errors[:5], "replaced": self.replaced, "expired": self.expired,
            "peak_queue_bytes": self.peak_queue_bytes, "peak_vram_bytes": self.peak_vram_bytes,
        }


class LiveEngine:
    def __init__(self, detect: Callable[[Frame], list[Rect] | Analysis], source: LiveSource, sink: LiveSink,
                 capture_fps: float = 30.0, delay_s: float = 1.5, max_gap_s: float = 1.0,
                 max_queue: int | None = None, clock: Callable[[], float] = time.perf_counter,
                 *, max_bytes: int = 768 << 20, max_age_s: float | None = None,
                 kind: str = "floating", ram_bytes: int = 1536 << 20,
                 vram_bytes: int = 2 << 30, process_bytes: int = 3 << 30):
        if not all(math.isfinite(x) and x >= 0 for x in (capture_fps, delay_s, max_gap_s)) or not capture_fps:
            raise ValueError("invalid timing")
        if kind not in {"auto", "hud", "panel", "menu", "floating"}:
            raise ValueError("invalid motion profile")
        if max_bytes <= 0 or ram_bytes < max_bytes or vram_bytes <= 0 or process_bytes < ram_bytes:
            raise ValueError("invalid buffer budget (CPU surfaces only)")
        self.process_bytes, self.vram_bytes = process_bytes, vram_bytes
        self.kind, self.max_bytes = kind, max_bytes
        self.history_bytes = ram_bytes - max_bytes
        self.max_age_s = delay_s + .5 if max_age_s is None else max_age_s
        if not math.isfinite(self.max_age_s) or self.max_age_s < delay_s:
            raise ValueError("invalid deadline")
        self._queued = 0
        self._eof = threading.Event()
        self._publish = threading.RLock()
        self._control = threading.Lock()
        self._last_size = None
        self._last_id = -1
        self.detect = detect
        self.source, self.sink = source, sink
        self.capture_fps = capture_fps
        self.delay_s = delay_s
        self.max_gap_s = max_gap_s
        self.max_queue = min(256, int(capture_fps * (delay_s + .5)) + 2) if max_queue is None else max_queue
        if not 1 <= self.max_queue <= 256:
            raise ValueError("invalid queue capacity")
        self.clock = clock
        self.stop_event = threading.Event()
        self.stats = LiveStats()
        self._queue: deque[Frame] = deque()
        self._qlock = threading.Lock()
        self._latest: Frame | None = None
        self._latest_lock = threading.Condition()
        self._analyses: deque[Analysis] = deque(maxlen=256)
        self._alock = threading.Lock()
        self._pending = None
        self._pending_lock = threading.Condition()
        self._taken_id = -1
        # v0.8.3: frames wait `delay_s` anyway. Workers compose them as soon as both
        # neighbouring analyses exist; the output loop reuses a result only when its
        # decision is still identical, otherwise it composes again (same function).
        self.cv_threads = 2 if (os.cpu_count() or 4) >= 8 else 1
        self.prepare_workers = min(3, max(1, (os.cpu_count() or 4) // 4))
        self._prepared: dict[int, tuple] = {}
        self._claimed: set[int] = set()
        self._plock = threading.Lock()
        self._pready = threading.Condition(self._plock)

    # ------------------------------------------------------------------ control
    def stop(self) -> None:
        with self._control:
            if self.stop_event.is_set():
                return
            self.stop_event.set()
        with self._qlock:
            self._queue.clear()
            self._queued = 0
        try:
            if hasattr(self.sink, "neutralize"):
                # Interruptible sinks must latch closed and cancel any in-flight publication.
                self.stats.events['sink_neutralized'] += 1
                self.sink.neutralize()
            elif self._last_size:
                # Legacy synchronous file sinks must finish an in-flight write first.
                with self._publish:
                    self.sink.write(Frame.make(self._last_id + 1, self.clock()*1000, safe_slate(self._last_size)))
                    self.stats.emitted += 1
                    self.stats.block(self._last_id + 1, getattr(self, '_stop_reason', 'shutdown'))
        except Exception as exc:
            self.stats.errors.append("neutralize: " + type(exc).__name__)
        with self._pending_lock:
            self._pending = None
            self._pending_lock.notify_all()
        with self._latest_lock:
            self._latest_lock.notify_all()

    def _fail(self, where: str, exc: BaseException) -> None:
        from streamguard.core.errors import OcrUnavailableError
        self._stop_reason = ("resource_budget" if isinstance(exc, MemoryError) else
                             "ocr_failure" if isinstance(exc, OcrUnavailableError) else where + "_failure")
        self.stats.events[self._stop_reason] += 1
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
                        self._eof.set()
                        break
                else:
                    f = Frame.make(fid, now * 1000.0, img)
                    fid += 1
                    self.stats.captured += 1
                    if self._last_size and f.size != self._last_size:
                        # Recalibration must precede publication, even on a resize back.
                        raise ValueError("live resolution changed")
                    self._last_size = f.size
                    if f.image.nbytes > min(self.max_bytes, self.history_bytes):
                        raise MemoryError("frame exceeds budget")
                    with self._qlock:
                        if self.stop_event.is_set():
                            break
                        while (len(self._queue) >= self.max_queue or self._queued + f.image.nbytes > self.max_bytes):
                            self._queued -= self._queue.popleft().image.nbytes
                            self.stats.dropped_queue_full += 1
                            self.stats.events['queue_overflow'] += 1
                        self._queue.append(f)
                        self._queued += f.image.nbytes
                        self.stats.peak_queue_bytes = max(self.stats.peak_queue_bytes, self._queued)
                    with self._latest_lock:
                        self._latest = f
                        self._latest_lock.notify_all()
                nxt += period
                self.stop_event.wait(max(0.0, nxt - self.clock()))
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
                self._inference_id = last_id
                result = self.detect(f)
                entry = result if isinstance(result, Analysis) else Analysis(f, tuple(result))
                if entry.frame is not f:
                    raise ValueError("wrong analysis frame")
                if self.stop_event.is_set():
                    break
                t1 = self.clock()
                with self._alock:
                    if len(entry.rects) > 4096:
                        raise MemoryError("region budget exceeded")
                    if entry.states:
                        entry = replace(entry, states=tuple(RegionState.PROVISIONAL if s is RegionState.DETECTED
                                                            else s for s in entry.states))
                    self._analyses.append(entry)
                    self._inference_id = None
                    while self._analyses and (
                        f.pts_ms - self._analyses[0].frame.pts_ms > 1000 * (self.max_age_s + self.max_gap_s)
                        or sum(a.frame.image.nbytes + sum(tile.nbytes for _, tile in a.tiles)
                               for a in self._analyses) > self.history_bytes
                    ):
                        self._analyses.popleft()
                # Publish masks first. At most one waiting recognition job, newest wins.
                if entry.complete and hasattr(self.detect, "refine"):
                    with self._pending_lock:
                        if not self.stop_event.is_set():
                            if self._pending is not None:
                                self.stats.events['recognition_replaced'] += 1
                            self._pending = entry
                            self._pending_lock.notify()
                self.stats.analysed += 1
                self.stats.analysis_ms.append((t1 - t0) * 1000)
                self.stats.analysis_age_ms.append((t1 - f.pts_ms / 1000.0) * 1000)
        except Exception as exc:  # noqa: BLE001
            self._fail("analysis", exc)

    def _upgrade(self, result: Analysis) -> bool:
        """Atomically enrich only the exact pending capture. Never shrink a privacy mask."""
        with self._alock:
            if self.stop_event.is_set() or result.frame.frame_id <= self._taken_id:
                return False
            if self.clock() - result.frame.pts_ms / 1000 > self.max_age_s:
                return False
            for i, old in enumerate(self._analyses):
                if old.frame is not result.frame:
                    continue
                if (old.rects != result.rects or not old.complete or not result.complete
                        or len(result.states) != len(old.rects)):
                    return False
                if any(r not in old.rects or tile.shape != (r.h, r.w, 3) or tile.dtype != np.uint8
                       or tile.flags.writeable for r, tile in result.tiles):
                    return False
                used = sum(a.frame.image.nbytes + sum(tile.nbytes for _, tile in a.tiles)
                           for a in self._analyses if a is not old)
                if used + result.frame.image.nbytes + sum(t.nbytes for _, t in result.tiles) > self.history_bytes:
                    return False
                self._analyses[i] = result
                return True
            return False

    def _recognition_loop(self):
        try:
            while not self.stop_event.is_set():
                with self._pending_lock:
                    self._pending_lock.wait_for(lambda: self._pending is not None or self.stop_event.is_set(), .05)
                    job, self._pending = self._pending, None
                if job is None or self.stop_event.is_set():
                    continue
                def publish(update):
                    return update.frame is job.frame and self._upgrade(update)
                self.detect.refine(job, publish)
        except Exception as exc:
            self._fail("recognition", exc)

    def _prepare_loop(self) -> None:
        try:
            while not self.stop_event.is_set():
                with self._qlock:
                    frames = list(self._queue)
                head_id = frames[0].frame_id if frames else None
                with self._plock:
                    if head_id is not None:
                        for k in [k for k in self._prepared if k < head_id]:
                            del self._prepared[k]
                        self._claimed = {k for k in self._claimed if k >= head_id}
                job = None
                for f in frames:
                    with self._plock:
                        if f.frame_id in self._claimed:
                            continue
                    with self._alock:
                        decision = decide(f, tuple(self._analyses), self.max_gap_s)
                    if decision.reason in ('no_past', 'no_future'):
                        break  # later frames are not decidable either
                    if decision.state is State.BLOCKED or decision.anchor.frame is f:
                        continue  # nothing to precompute
                    with self._plock:
                        if f.frame_id in self._claimed:
                            continue
                        self._claimed.add(f.frame_id)
                    job = (f, decision)
                    break
                if job is None:
                    self.stop_event.wait(.003)
                    continue
                f, decision = job
                events = Counter()
                kept = []
                with PROFILER.stage("live.prepare.motion"):
                    result = base(f, decision, self.kind, events, out_motion=kept)
                with self._plock:
                    # Prepared outputs share the frame-queue budget (half of it at most).
                    used = sum(p[1][1].nbytes for p in self._prepared.values() if p[1][1] is not None)
                    size = result[1].nbytes if result[1] is not None else 0
                    if len(self._prepared) < self.max_queue and used + size <= self.max_bytes // 2:
                        self._prepared[f.frame_id] = (motion_key(f, decision), result, events,
                                                      geometry_key(f, decision), kept[0] if kept else None)
                    else:
                        self.stats.events['prepare_budget'] += 1
                    self._pready.notify_all()
        except Exception as exc:  # noqa: BLE001
            self._fail("prepare", exc)

    def _output_loop(self) -> None:
        slate = None
        try:
            while not self.stop_event.is_set():
                with self._qlock:
                    head = self._queue[0] if self._queue else None
                if head is None:
                    if self._eof.is_set():
                        return
                    self.stop_event.wait(.002)
                    continue
                t = head.pts_ms / 1000
                remaining = t + self.delay_s - self.clock()
                if remaining > 0:
                    self.stop_event.wait(remaining)
                    continue
                with self._qlock:
                    if not self._queue or self._queue[0] is not head:
                        continue
                    self._queued -= self._queue.popleft().image.nbytes
                PROFILER.add("live.output.late_at_pop", (self.clock() - t - self.delay_s) * 1000)
                it0 = self.clock()
                with self._alock:
                    PROFILER.add("live.output.alock_wait", (self.clock() - it0) * 1000)
                    self._taken_id = head.frame_id
                    decision = decide(head, tuple(self._analyses), self.max_gap_s)
                    reason = decision.reason
                    pending = getattr(self, '_inference_id', None)
                    if reason in ('no_past', 'no_future') and pending is not None and pending >= head.frame_id:
                        reason = 'analysis_late'
                with self._plock:
                    # A worker is already on this frame: wait for it rather than doing the
                    # same work twice, never beyond the publication deadline.
                    limit = t + self.max_age_s - .08
                    w0 = self.clock()
                    while (head.frame_id in self._claimed and head.frame_id not in self._prepared
                           and not self.stop_event.is_set() and self.clock() < limit):
                        self._pready.wait(min(.01, max(0., limit - self.clock())))
                    PROFILER.add("live.output.wait_prepare", (self.clock() - w0) * 1000)
                    pre = self._prepared.pop(head.frame_id, None)
                    self._claimed.discard(head.frame_id)
                placements = [] if hasattr(self.sink, 'record_placements') else None
                if (pre is not None and decision.state is not State.BLOCKED
                        and pre[0] == motion_key(head, decision)):
                    events = pre[2]
                    events['prepared_hit'] += 1
                    with PROFILER.stage("live.output.compose_prepared"):
                        state, out = compose(head, decision, self.kind, events, placements, prepared=pre[1])
                elif (pre is not None and pre[4] is not None and decision.state is not State.BLOCKED
                        and pre[3] == geometry_key(head, decision)):
                    # Recognition changed masks or public regions since: the motion
                    # residual is still valid, only the painting is redone.
                    events = pre[2]
                    events['prepared_motion_hit'] += 1
                    with PROFILER.stage("live.output.compose_motion"):
                        state, out = compose(head, decision, self.kind, events, placements, motion_result=pre[4])
                else:
                    events = Counter()
                    events['inline_' + ('blocked' if decision.state is State.BLOCKED else
                                        'exact' if decision.future is None else
                                        'unprepared' if pre is None else 'key_changed')] += 1
                    with PROFILER.stage("live.output.compose_inline"):
                        state, out = compose(head, decision, self.kind, events, placements)
                self.stats.events.update(events)
                if out is None and not reason:
                    reason = 'motion_dense' if events['motion_dense'] else 'motion_cells'
                with self._publish:
                    if self.stop_event.is_set():
                        return
                    if self.clock() - t > self.max_age_s:
                        self.stats.expired += 1
                        reason = 'output_expired'
                        out = None
                    if out is None:
                        self.stats.motion_blanked += int(reason in ('motion_dense', 'motion_cells'))
                        state = State.BLOCKED
                        if slate is None:
                            slate = safe_slate(head.size)
                        out = slate
                        self.stats.block(head.frame_id, reason)
                    else:
                        self.stats.replaced += int(state is State.REPLACED)
                        self.stats.masked_regions += len(decision.masks)
                    output = Frame.make(head.frame_id, head.pts_ms, out)
                    if hasattr(self.sink, "record_state"):
                        self.sink.record_state(state)
                    if placements is not None:
                        self.sink.record_placements(tuple(placements) if state == State.REPLACED else ())
                    with PROFILER.stage("live.output.sink_write"):
                        self.sink.write(output)
                    self._last_id = head.frame_id
                    PROFILER.add("live.output.iteration", (self.clock() - it0) * 1000)
                    self.stats.emitted += 1
                    self.stats.output_delay_ms.append((self.clock() - t) * 1000)
        except Exception as exc:
            self._fail("output", exc)

    def run(self, duration_s: float | None = None) -> LiveStats:
        t0 = self.clock()
        # v0.8.4 (D074): several threads already run OpenCV concurrently (prepare workers,
        # output, capture). OpenCV's own per-call thread pool then oversubscribes the CPU:
        # measured 7.5 -> 4.5-5.5 cores with better throughput at 1-2 threads per call.
        cv_threads = cv2.getNumThreads()
        if self.cv_threads:
            cv2.setNumThreads(self.cv_threads)
        threads = [threading.Thread(target=self._capture_loop, name="sg-capture", daemon=True),
                   threading.Thread(target=self._analysis_loop, name="sg-analysis", daemon=True),
                   threading.Thread(target=self._output_loop, name="sg-output", daemon=True)]
        if hasattr(self.detect, "refine"):
            threads.append(threading.Thread(target=self._recognition_loop, name="sg-recognition", daemon=True))
        for i in range(self.prepare_workers):
            threads.append(threading.Thread(target=self._prepare_loop, name=f"sg-prepare-{i}", daemon=True))
        for th in threads:
            th.start()
        try:
            next_probe = t0
            while not self.stop_event.is_set():
                if self.clock() >= next_probe:
                    usage = process_vram_bytes()
                    if usage is not None:
                        self.stats.peak_vram_bytes = max(usage, self.stats.peak_vram_bytes or 0)
                    if ((usage or 0) > self.vram_bytes or
                            (_peak_working_set_mb() or 0) * 1e6 > self.process_bytes):
                        self._fail("memory budget", MemoryError())
                        break
                    next_probe = self.clock() + .5
                if duration_s is not None and self.clock() - t0 >= duration_s:
                    break
                if self._eof.is_set() and not threads[2].is_alive():
                    self.stop_event.set()
                    break
                time.sleep(.005)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()
            with self._pending_lock:
                self._pending = None
                self._pending_lock.notify_all()
            with self._latest_lock:
                self._latest_lock.notify_all()
            for th in threads:
                th.join(timeout=.1)
            with self._alock:
                self._analyses.clear()
            with self._plock:
                self._prepared.clear()
            with self._latest_lock:
                self._latest = None
            self.stats.wall_s = self.clock() - t0
            if self.cv_threads:
                cv2.setNumThreads(cv_threads)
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
        self._last_at = time.perf_counter()
        self.ended = False

    def read(self) -> np.ndarray | None:
        img = self._cam.grab()
        if img is None:  # screen unchanged since the last grab: repeat it (constant cadence)
            if time.perf_counter() - self._last_at > 1:
                raise TimeoutError("no fresh desktop frame")
            return self._last
        self._last_at = time.perf_counter()
        self._last = img
        return img

    def close(self) -> None:
        try:
            self._cam.release()
        except Exception:  # noqa: BLE001
            pass
