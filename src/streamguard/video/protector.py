"""Offline video protection: OCR keyframes + bidirectional tracking over a bounded buffer.

How a chunk [a, b) between two OCR keyframes is protected:
* regions found at ``a`` are tracked forward; if a track is lost, the last position is
  held as an opaque block until ``b`` (fail closed: the text may still be there);
* regions found at ``b`` are tracked backward, so a name that appears between keyframes
  is hidden from its first visible frame (this is why output is delayed by the buffer);
* scene cuts and resolution changes end the chunk: no track crosses them;
* if an OCR pass fails, every frame of the chunk becomes a neutral slate.

Limits: a text that appears *and* disappears between two keyframes is not seen; scale
changes are only resynchronised at keyframes. Keep the interval small.
"""

from __future__ import annotations

import ctypes
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable

import cv2
import numpy as np

from streamguard.core.profiling import PROFILER
from streamguard.ocr.incremental import IncrementalReader
from streamguard.anonymize.aliases import ReplacementMode
from streamguard.classification.layout import scoreboard_names
from streamguard.anonymize.aliases import normalize_name
from streamguard.classification.rules import Category, RuleBasedClassifier, close_text
from streamguard.core.geometry import Rect
from streamguard.core.types import RegionLevel, RegionSource, TextRegion, new_region_id
from streamguard.pipeline.static_pipeline import RegionRequest, StaticImagePipeline
from streamguard.privacy.failsafe import OutputState, RegionStatus, safe_slate
from streamguard.style.fonts import FontMatch
from streamguard.video.frames import Frame, VideoSink, VideoSource
from streamguard.video.sprites import SpriteCache
from streamguard.video.tracker import PlanarTracker, TemplateTracker, Track, to_gray

log = logging.getLogger(__name__)

DEFAULT_CATEGORIES = frozenset({Category.PLAYER_NAME, Category.COORDINATES, Category.SERVER_INFO,
                                Category.SESSION_CODE})


class FrameState(str, Enum):
    PROTECTED = "protected"
    DEGRADED = "degraded"  # opaque fallback or held (lost) region in this frame
    BLOCKED = "blocked"  # neutral slate


@dataclass(slots=True)
class VideoPolicy:
    known_names: list[str] = field(default_factory=list)
    min_score: float = 0.9  # 0.9 = declared names / strong rules only; 0.5 adds suggestions
    categories: frozenset = DEFAULT_CATEGORIES
    mode: ReplacementMode = ReplacementMode.NUMBERED
    custom_text: str | None = None
    fixed_zones: list[Rect] = field(default_factory=list)  # always masked (e.g. minimap)
    # Name zones, relative to the frame (x, y, w, h in 0..1), e.g. a scoreboard name column:
    # every word read inside that contains a letter is treated as a name.
    name_zones: list[tuple[float, float, float, float]] = field(default_factory=list)
    zones_only: bool = False  # OCR only inside name_zones (faster; text elsewhere is NOT detected)
    scoreboards: bool = True  # layout signal: name column of scoreboards / leaderboards
    learn_names: bool = True  # names found by layout/zones are then recognised by text (memory only)
    shared_column_style: bool = True  # one font per name column (consistent scoreboards)
    refine_small_text: bool = True  # re-read clusters of small text (distant panels) at 2x
    # Look-ahead delay (frames): output is held back this many frames so a name first read at
    # frame N is also hidden on the buffered frames before N (backward tracking). Adds
    # lookahead_frames / fps of latency and one frame of memory per buffered frame (D043).
    lookahead_frames: int = 30
    # Keyframes: text detection on the whole frame, recognition only of new or changed lines
    # (unchanged lines reuse their reading). Full read every ``ocr_refresh`` keyframes (D044).
    incremental_ocr: bool = False  # prototype: measured worse on real video (D044), off by default
    ocr_refresh: int = 8


def zone_rect(zone: tuple[float, float, float, float], width: int, height: int) -> Rect:
    x, y, w, h = zone
    return Rect(round(x * width), round(y * height), max(1, round(w * width)), max(1, round(h * height))).clip(width, height)


@dataclass(slots=True)
class Detection:
    text: str | None
    rect: Rect
    held: bool = False  # lost track kept as an opaque block
    age: int = 0  # keyframes since the OCR last read it (carried by tracking)
    reason: str = ""  # why it was detected (diagnostics only: zone, layout, rule:<category>)


@dataclass(slots=True)
class FrameStats:
    frame_id: int
    pts_ms: float
    keyframe: bool
    cut: bool
    regions: int
    held: int
    state: FrameState
    timings_ms: dict = field(default_factory=dict)


@dataclass(slots=True)
class VideoReport:
    frames_in: int = 0
    frames_out: int = 0
    keyframes: int = 0
    cuts: list[int] = field(default_factory=list)
    max_buffered: int = 0
    frames: deque[FrameStats] = field(default_factory=lambda: deque(maxlen=4096))
    states: dict[FrameState, int] = field(default_factory=lambda: dict.fromkeys(FrameState, 0))
    timings_ms: dict = field(default_factory=dict)
    wall_s: float = 0.0
    processed_fps: float = 0.0
    peak_memory_mb: float | None = None
    cancelled: bool = False
    duplicates: int = 0  # frames identical to the previous one (output reused, no processing)
    motion_keyframes: int = 0  # keyframes forced by fast camera motion
    errors: deque[str] = field(default_factory=lambda: deque(maxlen=256))


def _peak_working_set_mb() -> float | None:
    """Peak RSS of this process (Windows), None elsewhere."""
    try:
        class PMC(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        if k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            return pmc.PeakWorkingSetSize / 1e6
    except (AttributeError, OSError):
        pass
    return None


def _stats(values: list[float]) -> dict:
    if not values:
        return {"p50": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0, "n": 0}
    return {"p50": round(float(np.percentile(values, 50)), 2), "p95": round(float(np.percentile(values, 95)), 2),
            "p99": round(float(np.percentile(values, 99)), 2), "max": round(float(max(values)), 2), "n": len(values)}


class _OcrFailed(Exception):
    pass


class VideoProtector:
    def __init__(self, pipeline: StaticImagePipeline, policy: VideoPolicy | None = None,
                 keyframe_interval: int = 4, cut_threshold: float = 0.3,
                 tracker: TemplateTracker | None = None, motion_threshold: float = 5.0,
                 use_sprites: bool = True, use_planar: bool = True):
        if keyframe_interval < 1:
            raise ValueError("keyframe_interval must be >= 1")
        self.pipe = pipeline
        self.policy = policy or VideoPolicy()
        self.k = keyframe_interval
        self.cut_threshold = cut_threshold
        # Mean absolute difference (0-255) between consecutive downscaled frames above which
        # every frame is read (camera moving fast: tracking between keyframes is unreliable).
        self.motion_threshold = motion_threshold
        self.dup_tolerance = 6  # max per-pixel difference (0-255) for a repeated frame
        self.tracker = tracker or TemplateTracker()
        self.planar = use_planar
        self.planar_tracker = PlanarTracker()
        self._inc = (IncrementalReader(self.pipe.ocr, self._full_read, refresh_every=self.policy.ocr_refresh)
                     if self.policy.incremental_ocr and not self.policy.zones_only
                     and IncrementalReader.supported(self.pipe.ocr) else None)
        self.classifier = RuleBasedClassifier(self.policy.known_names)
        self.emergency = False  # True -> every output frame is a neutral slate
        self._fonts: dict[str, FontMatch] = {}
        self._col_style: dict[str, tuple[FontMatch, bool]] = {}  # text -> (column font, shared size)
        self.sprites: SpriteCache | None = SpriteCache() if use_sprites else None

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _signature(image: np.ndarray) -> np.ndarray:
        small = cv2.resize(image, (64, 36), interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256])
        return cv2.normalize(hist, None).flatten()

    @staticmethod
    def _small(image: np.ndarray) -> np.ndarray:
        g = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
        return cv2.resize(g, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32)

    def _is_cut(self, prev: Frame | None, cur: Frame, prev_sig, cur_sig) -> bool:
        if prev is None:
            return False
        if prev.size != cur.size:
            return True
        dist = cv2.compareHist(prev_sig, cur_sig, cv2.HISTCMP_BHATTACHARYYA)
        return dist > self.cut_threshold

    def _read_words(self, frame: Frame) -> list[tuple[str, Rect]]:
        """OCR words of the frame, or only of the padded name zones when ``zones_only``."""
        H, W = frame.image.shape[:2]
        zones = [zone_rect(z, W, H) for z in self.policy.name_zones]
        try:
            if self.policy.zones_only and zones:
                words = []
                for z in zones:
                    crop = z.pad(8).clip(W, H)
                    with PROFILER.stage("kf.ocr_zone"):
                        res = self.pipe.ocr.detect(np.ascontiguousarray(frame.image[crop.to_slices()]))
                    words += [(w.text, Rect(w.rect.x + crop.x, w.rect.y + crop.y, w.rect.w, w.rect.h))
                              for w in res.words]
                return words
            if self._inc is not None:
                return self._inc.read(frame.image)
            return self._full_read(frame.image)
        except Exception as exc:  # noqa: BLE001 - unknown scope: caller blocks the chunk
            raise _OcrFailed(exc.__class__.__name__) from exc

    def _full_read(self, image: np.ndarray) -> list[tuple[str, Rect]]:
        try:
            with PROFILER.stage("kf.ocr_full"):
                res = self.pipe.ocr.detect(np.ascontiguousarray(image))
            words = [(w.text, w.rect) for w in res.words]
            if self.policy.refine_small_text:
                with PROFILER.stage("kf.ocr_small_text"):
                    words = self._refine_small(image, words, res.weak)
            return words
        except Exception as exc:  # noqa: BLE001 - unknown scope: caller blocks the chunk
            raise _OcrFailed(exc.__class__.__name__) from exc

    def _refine_small(self, image: np.ndarray, words: list[tuple[str, Rect]], weak: list[Rect],
                      small_h: int = 16, max_regions: int = 4, scale: float = 2.0) -> list[tuple[str, Rect]]:
        """Distant in-world panels carry text a few pixels high that the full-frame pass reads
        badly or not at all. Clusters of small (or unreadable) boxes are cropped, enlarged and
        read again; their words replace the first reading inside each cluster."""
        H, W = image.shape[:2]
        boxes = [r for _, r in words if r.h < small_h] + [r for r in weak if r.h < small_h * 1.4]
        if len(boxes) < 3:
            return words
        f = 4  # cluster on a 1/4 grid
        grid = np.zeros((H // f + 1, W // f + 1), np.uint8)
        for r in boxes:
            grid[r.y // f : (r.y + r.h) // f + 1, r.x // f : (r.x + r.w) // f + 1] = 1
        grid = cv2.dilate(grid, np.ones((7, 5), np.uint8))
        n, labels, stats, _ = cv2.connectedComponentsWithStats(grid, 8)
        regions = []
        for i in range(1, n):
            x, y, w, h, _ = stats[i]
            r = Rect(x * f, y * f, w * f, h * f).pad(8).clip(W, H)
            count = sum(1 for b in boxes if r.x <= b.x + b.w / 2 < r.x + r.w and r.y <= b.y + b.h / 2 < r.y + r.h)
            if count >= 3 and r.area <= 0.15 * W * H:
                regions.append((count, r))
        for _, r in sorted(regions, key=lambda e: -e[0])[:max_regions]:
            crop = cv2.resize(np.ascontiguousarray(image[r.to_slices()]), None, fx=scale, fy=scale,
                              interpolation=cv2.INTER_CUBIC)
            res = self.pipe.ocr.detect(crop)
            inside = lambda b: r.x <= b.x + b.w / 2 < r.x + r.w and r.y <= b.y + b.h / 2 < r.y + r.h  # noqa: E731
            # A second pass may miss a reliable first reading. Preserve it as evidence.
            originals = [(t, b) for t, b in words if inside(b)]
            words = [(t, b) for t, b in words if not inside(b)]
            for w in res.words:
                b = w.rect
                words.append((w.text, Rect(r.x + int(b.x / scale), r.y + int(b.y / scale),
                                           max(1, int(round(b.w / scale))), max(1, int(round(b.h / scale))))))
            for text, box in originals:
                if not any(self._same_text(text, t) and not box.intersection(b).is_empty
                           for t, b in words):
                    words.append((text, box))
        return words

    def _detect(self, frame: Frame) -> list[Detection]:
        H, W = frame.image.shape[:2]
        zones = [zone_rect(z, W, H) for z in self.policy.name_zones]
        regions = [TextRegion(new_region_id("d"), rect.as_polygon(), text, 1.0, RegionSource.OCR, RegionLevel.WORD)
                   for text, rect in self._read_words(frame) if text and any(ch.isalnum() for ch in text)]
        board = scoreboard_names(regions) if self.policy.scoreboards else set()
        out = []
        for region in regions:
            text, rect = region.text, region.rect
            t_c = time.perf_counter()
            c = self.classifier.classify(region)
            PROFILER.add("kf.classify", (time.perf_counter() - t_c) * 1000)
            cx, cy = rect.x + rect.w / 2, rect.y + rect.h / 2
            in_zone = any(z.x <= cx < z.x + z.w and z.y <= cy < z.y + z.h for z in zones)
            if in_zone and any(ch.isalpha() for ch in text):
                # Name zone: confidentiality first, any word with a letter is treated as a name
                # (a header or a quantity drawn inside the zone gets replaced too).
                structural, reason = True, "zone"
            elif region.id in board and Category.PLAYER_NAME in self.policy.categories:
                structural, reason = True, "layout"
            elif c.category in self.policy.categories and c.score >= self.policy.min_score:
                structural = c.category is Category.PLAYER_NAME
                reason = f"rule:{c.category.value}:{(c.reasons or [''])[0]}"
            else:
                continue
            if structural:
                if self.policy.learn_names:
                    self.classifier.learn(text)
                rect = self._room_for_alias(region, regions, W)
            out.append(Detection(text, rect, reason=reason))
        if self.policy.scoreboards and Category.PLAYER_NAME in self.policy.categories:
            out += self._column_members(regions, out)
        return out

    def _column_members(self, regions: list[TextRegion], found: list[Detection]) -> list[Detection]:
        """Repeated pattern: in a column of names (>= 3 left-aligned names), any other word
        that starts at the column's left edge, within its rows, and is not a value is a name
        too (a name the OCR read in pieces, e.g. "Fl" + "oppaXD", or misread beyond
        recognition). Nothing here is learned (pieces are not names on their own)."""
        from streamguard.classification.layout import is_value

        extra: list[Detection] = []
        taken = {(d.rect.x, d.rect.y) for d in found}
        for col in self._columns(found):
            xs = sorted(d.rect.x for d in col)
            hs = sorted(d.rect.h for d in col)
            h = hs[len(hs) // 2]
            ys = sorted(d.rect.y for d in col)
            gaps = [b - a for a, b in zip(ys, ys[1:]) if b - a > 0.6 * h]
            stride = sorted(gaps)[len(gaps) // 2] if gaps else 2 * h
            x_lo, x_hi = xs[0] - h, xs[-1] + 2 * h
            y_lo, y_hi = ys[0] - stride * 1.6, ys[-1] + stride * 1.6
            for r in regions:
                rr = r.rect
                if (rr.x, rr.y) in taken or not r.text or is_value(r.text):
                    continue
                if self.classifier.classify(r).category is Category.NON_SENSITIVE:
                    continue  # headers and labels ("MOST", "TIME", "Played")
                if not any(ch.isalpha() for ch in r.text) or (r.text.isupper() and len(r.text) <= 5):
                    continue  # rank numbers, "YOU"-style labels
                if rr.y < ys[0] - 0.5 * h and (any(c.isupper() for c in r.text) and r.text.upper() == r.text
                                                or abs(rr.x - xs[len(xs) // 2]) > 0.6 * h):
                    continue  # above the list: a header ("PEARLS HOVERED") unless it is aligned like a row
                if x_lo <= rr.x <= x_hi and y_lo <= rr.y <= y_hi and 0.5 * h <= rr.h <= 1.8 * h:
                    extra.append(Detection(r.text, rr, reason="column"))
                    taken.add((rr.x, rr.y))
        # Pieces of one name on one row become one detection (one alias per row): merged
        # with each other and with an adjacent name already found.
        out: list[Detection] = []
        for d in extra:
            target = None
            for o in found + out:
                same_row = abs((o.rect.y + o.rect.h / 2) - (d.rect.y + d.rect.h / 2)) < 0.5 * max(o.rect.h, d.rect.h)
                gap = max(o.rect.x, d.rect.x) - min(o.rect.x2, d.rect.x2)
                if same_row and gap < 0.8 * max(o.rect.h, d.rect.h):
                    target = o
                    break
            if target is None:
                out.append(d)
            else:
                target.rect = target.rect.union(d.rect)
                if target in out:
                    target.text = (target.text or "") + (d.text or "")
        return out

    @staticmethod
    def _room_for_alias(region: TextRegion, regions: list[TextRegion], width: int) -> Rect:
        """Widen a short name's box to the right, over free space only (up to the next word of
        its row), so an alias such as "Joueur 12" is not shrunk to an unreadable size."""
        r = region.rect
        want = int(0.62 * r.h * 9)  # ~ width of "Joueur 00" at the same height
        if r.w >= want:
            return r
        cy = r.y + r.h / 2
        limit = width
        for o in regions:
            if o is region:
                continue
            orr = o.rect
            if abs(orr.y + orr.h / 2 - cy) < 0.6 * max(r.h, orr.h) and orr.x >= r.x + r.w - 0.2 * r.h:
                limit = min(limit, orr.x)
        new_w = max(r.w, min(want, int(limit - r.h * 0.6) - r.x))
        return Rect(r.x, r.y, new_w, r.h)

    @staticmethod
    def _merge(dets: list[Detection]) -> list[Detection]:
        merged: list[Detection] = []
        for d in dets:
            for m in merged:
                inter = m.rect.intersection(d.rect).area
                if inter and inter >= 0.3 * min(m.rect.area, d.rect.area) and (m.text == d.text or m.held or d.held):
                    u = m.rect.union(d.rect)
                    # A union much larger than its parts means the boxes disagree (tracking vs
                    # reading): mask it rather than render an alias sized to the union.
                    m.held = (m.held and d.held) or u.area > 1.6 * max(m.rect.area, d.rect.area)
                    m.rect = u
                    m.text = m.text or d.text
                    break
            else:
                merged.append(Detection(d.text, d.rect, d.held))
        return merged

    # ------------------------------------------------------------------ chunk
    @staticmethod
    def _same_text(a: str | None, b: str | None) -> bool:
        if not a or not b:
            return False
        a, b = normalize_name(a), normalize_name(b)
        return a == b or (len(a) >= 5 and close_text(a, b))

    def _carry(self, frames: list[Frame], start: list[Detection], end_frame: Frame,
               end: list[Detection], min_score: float = 0.7, max_age: int = 2, grays=None) -> int:
        """Names seen at the previous keyframe but not re-read at this one (OCR misses small
        or moving text from frame to frame) are tracked to this keyframe and kept, so a name
        stays hidden while it remains visible (at most ``max_age`` keyframes without a new
        reading, to avoid a stale track drifting onto the scene). Returns how many were carried."""
        carried = 0
        if grays is None:
            grays = [to_gray(f.image) for f in frames] + [to_gray(end_frame.image)]
        for d in start:
            if d.held or not d.text or d.age >= max_age or any(self._same_text(d.text, e.text) for e in end):
                continue
            tr = self.tracker.start(grays[0], d.rect)
            for g in grays[1:]:
                tr = self.tracker.step(tr, g)
                if tr.lost:
                    break
            if not tr.lost and tr.score >= min_score:
                end.append(Detection(d.text, tr.rect, age=d.age + 1))
                carried += 1
        return carried

    def _track_chunk(self, frames: list[Frame], start: list[Detection],
                     end_frame: Frame | None, end: list[Detection], end_inside: bool, grays=None) -> list[list[Detection]]:
        """Regions per frame of ``frames`` (frames[0] is the start keyframe)."""
        n = len(frames)
        per: list[list[Detection]] = [[] for _ in range(n)]
        per[0].extend(start)
        if grays is None:
            grays = [to_gray(f.image) for f in frames]
        # Texts read at both keyframes: interpolate their box (robust to camera motion, where
        # template matching of small repeated rows can jump to the wrong row).
        m = (n - 1 if end_inside else n) if end_frame is not None else 0
        paired_start, paired_end = set(), set()
        if m > 0:
            for si, d in enumerate(start):
                best, best_dist = None, None
                for ei, e in enumerate(end):
                    if ei in paired_end or not d.text or not e.text:
                        continue
                    if not self._same_text(d.text, e.text):
                        continue
                    dist = abs(d.rect.x - e.rect.x) + abs(d.rect.y - e.rect.y)
                    if dist <= 6 * max(d.rect.h, e.rect.h) * m and (best_dist is None or dist < best_dist):
                        best, best_dist = ei, dist
                if best is None:
                    continue
                e = end[best]
                paired_start.add(si)
                paired_end.add(best)
                ra, rb = d.rect, e.rect
                step_move = max(abs(rb.x - ra.x), abs(rb.y - ra.y)) / m
                pad = int(step_move / 2) + 2
                # Fast motion: the interpolated box is uncertain, mask it opaquely instead of
                # rendering an alias sized to a padded box.
                uncertain = pad > 0.5 * max(ra.h, rb.h)
                for i in range(1, min(n, m)):
                    t = i / m
                    r = Rect(round(ra.x + (rb.x - ra.x) * t), round(ra.y + (rb.y - ra.y) * t),
                             round(ra.w + (rb.w - ra.w) * t), round(ra.h + (rb.h - ra.h) * t))
                    per[i].append(Detection(d.text, r.pad(pad), held=uncertain))
        # forward (texts only seen at the start keyframe): texts on one support are followed
        # together by a homography (LK + forward-backward check + RANSAC), each predicted box
        # validated against its own template; otherwise per-box template tracking.
        todo = [(si, d) for si, d in enumerate(start) if si not in paired_start]
        with PROFILER.stage("track.planar"):
            planar = self._planar_forward(grays[:n], [d for _, d in todo]) if (self.planar and todo and n > 1) else None
        for k, (si, d) in enumerate(todo):
            tr: Track = self.tracker.start(grays[0], d.rect)
            for i in range(1, n):
                tr = self.tracker.step(tr, grays[i])
                pr = planar[i][k] if planar is not None else None
                if pr is not None:
                    per[i].append(Detection(d.text, pr))
                    if tr.lost:  # re-seed the template tracker where the plane says it is
                        tr = self.tracker.start(grays[i], pr)
                    continue
                if tr.lost:
                    hold = tr.rect.pad(max(4, tr.rect.h // 2))
                    for j in range(i, n):
                        per[j].append(Detection(d.text, hold, held=True))
                    break
                per[i].append(Detection(d.text, tr.rect))
        # backward
        if end_frame is not None:
            if end_inside:
                per[n - 1].extend(end)
                anchor_gray, first = grays[n - 1], n - 2
            else:
                anchor_gray, first = grays[n] if len(grays) > n else to_gray(end_frame.image), n - 1
            for ei, d in enumerate(end):
                if ei in paired_end:
                    continue
                tr = self.tracker.start(anchor_gray, d.rect)
                for i in range(first, 0, -1):
                    tr = self.tracker.step(tr, grays[i])
                    if tr.lost:
                        # Lost going back in time: the text may have been sliding in (animated
                        # panel) rather than absent. Keep a widened opaque block on every earlier
                        # frame of the chunk (confidentiality first; a few blocked frames at most).
                        hold = tr.rect.pad(max(4, tr.rect.h), max(4, tr.rect.h))
                        for j in range(i, 0, -1):
                            per[j].append(Detection(d.text, hold, held=True))
                        break
                    per[i].append(Detection(d.text, tr.rect))
        return [self._merge(p) for p in per]

    def _planar_forward(self, grays: list[np.ndarray], dets: list[Detection]) -> list[list[Rect | None]]:
        """Per frame, per detection: box predicted by the group's homography and confirmed by
        the text's own appearance (normalised correlation >= 0.6 within 3 px), else None."""
        n = len(grays)
        out: list[list[Rect | None]] = [[None] * len(dets) for _ in range(n)]
        # groups: texts close to each other (same panel)
        groups: list[list[int]] = []
        for k, d in enumerate(dets):
            for g in groups:
                if any(not d.rect.pad(3 * d.rect.h).intersection(dets[j].rect).is_empty for j in g):
                    g.append(k)
                    break
            else:
                groups.append([k])
        Hh, Ww = grays[0].shape[:2]
        for g in groups:
            rects0 = [dets[k].rect.clip(Ww, Hh) for k in g]
            if any(r.is_empty for r in rects0):
                continue
            tpls = [grays[0][r.to_slices()] for r in rects0]
            pt = self.planar_tracker.start(grays[0], rects0)
            for i in range(1, n):
                pt = self.planar_tracker.step(pt, grays[i - 1], grays[i], rects0)
                if pt.lost:
                    break
                for k, r, tpl in zip(g, pt.rects, tpls):
                    if r.w < 4 or r.h < 4 or abs(r.h - tpl.shape[0]) > 0.5 * tpl.shape[0]:
                        continue
                    win = r.pad(3).clip(Ww, Hh)
                    t = cv2.resize(tpl, (r.w, r.h), interpolation=cv2.INTER_LINEAR)
                    if win.w < t.shape[1] or win.h < t.shape[0]:
                        continue
                    res = cv2.matchTemplate(grays[i][win.to_slices()], t, cv2.TM_CCOEFF_NORMED)
                    _, score, _, loc = cv2.minMaxLoc(res)
                    if np.isfinite(score) and score >= 0.6:
                        out[i][k] = Rect(win.x + loc[0], win.y + loc[1], r.w, r.h)
        return out

    @staticmethod
    def _columns(dets: list[Detection], min_size: int = 3) -> list[list[Detection]]:
        """Left-aligned columns of similar-height names (scoreboards, player lists)."""
        cand = sorted((d for d in dets if d.text and not d.held), key=lambda d: d.rect.y)
        groups: list[list[Detection]] = []
        for d in cand:
            for g in groups:
                # nearest member vertically: lists drawn in perspective drift sideways per row
                g0 = min(g, key=lambda m: abs(m.rect.y - d.rect.y)).rect
                if (abs(d.rect.x - g0.x) <= 1.0 * g0.h and abs(d.rect.h - g0.h) <= 0.45 * g0.h
                        and abs(d.rect.y - g0.y) <= 5 * g0.h):
                    g.append(d)
                    break
            else:
                groups.append([d])
        return [g for g in groups if len(g) >= min_size]

    def _column_fonts(self, image: np.ndarray, dets: list[Detection]) -> None:
        """One font per column: names in the same list share their style in the game, so the
        replacements must too (per-name font search gives inconsistent picks on a few pixels
        of text). The font with the best summed score over the column wins, and it is kept
        for the column until a cut (temporal consistency: a later keyframe never switches
        the font of a list already on screen; new rows adopt it). Rows of similar height
        share one size; a list seen in perspective (3D panel) keeps a size per row."""
        H, W = image.shape[:2]
        for col in self._columns(dets):
            known = [self._col_style[d.text] for d in col if d.text in self._col_style]
            if known:
                family = known[0][0]
            else:
                votes: dict[str, list[FontMatch]] = {}
                for d in col[:8]:
                    r = d.rect.clip(W, H)
                    if r.is_empty:
                        continue
                    try:
                        fm = self.pipe.analyzer.analyze(image, TextRegion(
                            new_region_id("c"), r.as_polygon(), d.text, 1.0, RegionSource.OCR, RegionLevel.WORD)).style.font
                    except Exception:  # noqa: BLE001 - style vote is best effort
                        continue
                    if fm is not None:
                        votes.setdefault(fm.font.path, []).append(fm)
                if not votes:
                    continue
                best = max(votes.values(), key=lambda v: sum(m.score for m in v))
                family = FontMatch(best[0].font, max(m.score for m in best), int(np.median([m.size_px for m in best])))
            hs = [d.rect.h for d in col]
            flat = max(hs) <= 1.25 * min(hs)
            for d in col:
                prev = self._col_style.get(d.text)
                if prev is None or prev[0].font.path != family.font.path:
                    if self.sprites is not None:
                        self.sprites.drop(d.text)  # rendered with another font
                if len(self._col_style) >= 1024:
                    self._col_style.pop(next(iter(self._col_style)))
                self._col_style[d.text] = (family, flat)

    @staticmethod
    def _bounds(dets: list[Detection], W: int, H: int) -> dict[int, Rect]:
        """Container limits per detection: stacked lines (a display name over an @id, rows of
        a list) are split at the middle of their overlap so no replacement is drawn over its
        neighbour. Horizontal neighbours on one line keep the space up to the next word."""
        out: dict[int, Rect] = {}
        for i, d in enumerate(dets):
            r = d.rect
            top, bottom = r.y - r.h, r.y2 + r.h
            for j, o in enumerate(dets):
                if i == j:
                    continue
                q = o.rect
                if min(r.x2, q.x2) <= max(r.x, q.x):  # no horizontal overlap
                    continue
                cy, oy = r.y + r.h / 2, q.y + q.h / 2
                if abs(cy - oy) < 0.5 * min(r.h, q.h):  # same line
                    continue
                if oy < cy:
                    top = max(top, int((q.y2 + r.y) / 2) if q.y2 > r.y else q.y2)
                else:
                    bottom = min(bottom, int((r.y2 + q.y) / 2) if r.y2 > q.y else q.y)
            out[i] = Rect(0, max(0, top), W, max(1, min(H, bottom) - max(0, top)))
        return out

    def _link_cards(self, dets: list[Detection]) -> None:
        """Player cards: an @id right under a name is the same player: one alias number."""
        for d in dets:
            if not d.text or not d.text.strip().startswith("@"):
                continue
            for o in dets:
                if o is d or not o.text or o.text.strip().startswith("@"):
                    continue
                dy = d.rect.y - o.rect.y
                if 0 < dy <= 1.6 * max(o.rect.h, d.rect.h) and abs(d.rect.x - o.rect.x) <= max(o.rect.h, d.rect.h):
                    self.pipe.aliases.link(d.text, o.text)
                    break

    def _render(self, frame: Frame, dets: list[Detection], keyframe: bool) -> tuple[np.ndarray, FrameState, dict]:
        H, W = frame.image.shape[:2]
        reqs: list[RegionRequest] = []
        with PROFILER.stage("render.layout"):
            if keyframe:
                self._link_cards(dets)
            bounds = self._bounds(dets, W, H)
        if keyframe and self.policy.shared_column_style:
            with PROFILER.stage("kf.column_style"):
                self._column_fonts(frame.image, dets)
        regions: list[TextRegion] = []
        hits: list = []
        for idx, d in enumerate(dets):
            r = d.rect.clip(W, H)
            if r.is_empty:
                continue
            region = TextRegion(new_region_id("v"), r.as_polygon(), d.text, 1.0, RegionSource.OCR, RegionLevel.WORD)
            regions.append(region)
            if self.sprites is not None and d.text and not d.held:
                with PROFILER.stage("sprites.match"):
                    m = self.sprites.match(d.text, r, frame.image, frame.frame_id)
                if m is not None:
                    hits.append(m)  # verified replacement, same original pixels: reuse it
                    continue
            mode = ReplacementMode.MASK if d.held else self.policy.mode
            # Keyframes re-run the font search (style may have changed); other frames reuse it.
            col = self._col_style.get(d.text) if d.text else None
            hint = col[0] if col else (None if keyframe or not d.text else self._fonts.get(d.text))
            reqs.append(RegionRequest(region, mode, self.policy.custom_text, hint,
                                      keep_font_size=bool(col and col[1]), bounds=bounds.get(idx)))
        for z in self.policy.fixed_zones:
            r = z.clip(W, H)
            if not r.is_empty:
                reqs.append(RegionRequest(TextRegion.manual(r), ReplacementMode.MASK))
        t = time.perf_counter()
        if reqs:
            res = self.pipe.protect(frame.image, reqs, known_regions=regions, verify=keyframe)
            image, pstate = res.image, res.state
        else:
            with PROFILER.stage("copy.frame"):
                res, image, pstate = None, np.array(frame.image), OutputState.PROTECTED
        if res is not None and pstate is not OutputState.BLOCKED:
            for req, rep in zip(reqs, res.reports):
                if keyframe and req.region.text and rep.font_match is not None:
                    if len(self._fonts) >= 1024:
                        self._fonts.pop(next(iter(self._fonts)))
                    self._fonts[req.region.text] = rep.font_match
                if (self.sprites is not None and req.region.text and rep.zone is not None
                        and rep.status is RegionStatus.REPLACED and rep.verification == "passed"):
                    self.sprites.put(req.region.text, req.region.rect, rep.zone, frame.image, image, frame.frame_id)
        if pstate is not OutputState.BLOCKED:
            with PROFILER.stage("sprites.paste"):
                for z, sp in hits:
                    SpriteCache.paste(image, z, sp)
        ms = (time.perf_counter() - t) * 1000
        if pstate is OutputState.BLOCKED:
            state = FrameState.BLOCKED
        elif pstate is OutputState.DEGRADED or any(d.held for d in dets):
            state = FrameState.DEGRADED
        else:
            state = FrameState.PROTECTED
        return image, state, {"protect": ms, "sprites": len(hits)}

    # ------------------------------------------------------------------ offline pre-scan
    def prescan(self, source: VideoSource, step: int | None = None,
                progress: Callable[[int, int], None] | None = None,
                cancel: Callable[[], bool] | None = None) -> int:
        """Offline only: read every ``step``-th frame once to learn names (layout, zones,
        @handles) before protecting, so a name is hidden from its first appearance even if
        it is only recognisable later in the video. Best effort: an OCR failure here only
        skips the frame (the protection pass stays fail-closed). Returns names learned."""
        step = step or max(2, self.k)  # plain words need 2 sightings to be learned (D037)
        before = self.classifier.known_count
        inc, self._inc = self._inc, None  # sparse frames: full reads only
        total = source.info.frame_count
        try:
            for frame in source.frames():
                if cancel and cancel():
                    break
                if frame.frame_id % step == 0:
                    try:
                        self._detect(frame)
                    except _OcrFailed:
                        log.warning("pre-scan: OCR failed on frame %d, skipped", frame.frame_id)
                if progress:
                    progress(frame.frame_id + 1, total)
        finally:
            source.close()
            self._inc = inc
        return self.classifier.known_count - before

    # ------------------------------------------------------------------ main loop
    def process(self, source: VideoSource, sink: VideoSink,
                progress: Callable[[int, int], None] | None = None,
                cancel: Callable[[], bool] | None = None) -> VideoReport:
        rep = VideoReport()
        t_start = time.perf_counter()
        if self._inc is not None:
            self._inc.reset()
        tim = {k: deque(maxlen=4096) for k in ("ocr", "tracking", "protect", "frame_total")}
        total = source.info.frame_count
        buf: list[Frame] = []
        start_dets: list[Detection] | None = None  # None = OCR failed for this chunk
        prev: Frame | None = None
        prev_sig = None
        prev_small = None
        cut_ids: set[int] = set()
        dup_ids: set[int] = set()
        last_out: list = []  # [image, state] of the last emitted frame

        def ocr(frame: Frame) -> list[Detection] | None:
            t = time.perf_counter()
            try:
                return self._detect(frame)
            except _OcrFailed as exc:
                rep.errors.append(f"frame {frame.frame_id}: OCR failed ({exc}), chunk blocked")
                log.error("OCR failed on frame %d: chunk blocked", frame.frame_id)
                return None
            finally:
                tim["ocr"].append((time.perf_counter() - t) * 1000)
                rep.keyframes += 1

        # Look-ahead queue: frames whose regions are known (tracked) but not yet rendered.
        # Items: [frame, dets | None (None = slate), keyframe, gray | None, cut_here]
        pending: deque = deque()
        lookahead = min(120, max(0, int(self.policy.lookahead_frames)))

        def drain(keep: int) -> None:
            while len(pending) > keep:
                f, dets, is_key, _, _ = pending.popleft()
                if dets is None:
                    emit(f, safe_slate(f.size), FrameState.BLOCKED, 0, 0, is_key, {})
                    continue
                if f.frame_id in dup_ids and last_out and not is_key:
                    # Identical to the previous input frame: identical protected output.
                    emit(f, last_out[0], last_out[1], len(dets), sum(d.held for d in dets), False, {"duplicate": 1})
                    continue
                t0 = time.perf_counter()
                img, state, ft = self._render(f, self._merge(dets), is_key)
                tim["protect"].append(ft["protect"])
                tim["frame_total"].append((time.perf_counter() - t0) * 1000)
                emit(f, img, state, len(dets), sum(d.held for d in dets), is_key, ft)

        def propagate_back(anchor_gray: np.ndarray, end_all: list[Detection], news: list[int]) -> None:
            """Names first read at the newest keyframe: followed backward through the queued
            frames (newest first) with the planar tracker, all texts of the keyframe serving as
            anchors of their panel, each predicted box re-verified. Lost: an opaque block on
            the older frames down to the previous keyframe only; never across a cut."""
            if not lookahead or not news or not pending:
                return
            with PROFILER.stage("track.lookahead_back"):
                items = []
                for item in reversed(pending):
                    if item[1] is None:
                        break
                    items.append(item)
                    if item[4]:  # first frame after a cut: older frames are another scene
                        break
                if not items:
                    return
                for item in items:
                    if item[3] is None:
                        item[3] = to_gray(item[0].image)
                boxes = self._planar_forward([anchor_gray] + [it[3] for it in items], end_all)
                for k in news:
                    d, last, holding = end_all[k], end_all[k].rect, False
                    for i, (f, dets, is_key, _, _) in enumerate(items, start=1):
                        b = boxes[i][k]
                        if b is not None and not holding:
                            last = b
                            if not any(o.text and self._same_text(o.text, d.text)
                                       and not o.rect.intersection(b).is_empty for o in dets):
                                dets.append(Detection(d.text, b))
                            continue
                        holding = True
                        dets.append(Detection(d.text, last.pad(max(4, last.h), max(4, last.h)), held=True))
                        if is_key:
                            break

        def emit(frame: Frame, image: np.ndarray, state: FrameState, n_reg: int, n_held: int,
                 keyframe: bool, ft: dict) -> None:
            out = Frame.make(frame.frame_id, frame.pts_ms, image)
            with PROFILER.stage("io.encode"):
                sink.write(out)
            last_out[:] = [image, state]
            rep.frames_out += 1
            rep.states[state] += 1
            dup_ids.discard(frame.frame_id)
            rep.frames.append(FrameStats(frame.frame_id, frame.pts_ms, keyframe, frame.frame_id in cut_ids,
                                         n_reg, n_held, state, ft))
            cut_ids.discard(frame.frame_id)
            if progress:
                progress(frame.frame_id + 1, total)

        def slate(frame: Frame, keyframe: bool) -> None:
            pending.append([frame, None, keyframe, None, frame.frame_id in cut_ids])
            drain(lookahead)

        def close_chunk(end_frame: Frame | None, end_dets: list[Detection] | None, end_inside: bool) -> None:
            nonlocal buf
            if not buf:
                return
            if self.emergency or start_dets is None or (end_frame is not None and end_dets is None):
                for i, f in enumerate(buf):
                    slate(f, i == 0)
                buf = []
                return
            t = time.perf_counter()
            try:
                with PROFILER.stage("track.gray_convert"):
                    grays = [to_gray(f.image) for f in buf]
                    if end_frame is not None and not end_inside:
                        grays.append(to_gray(end_frame.image))
                if end_frame is not None and end_dets is not None and not end_inside:
                    with PROFILER.stage("track.carry"):
                        self._carry(buf, start_dets, end_frame, end_dets, grays=grays)
                with PROFILER.stage("track.chunk"):
                    per = self._track_chunk(buf, start_dets, end_frame, end_dets or [], end_inside, grays)
            except Exception as exc:  # noqa: BLE001
                rep.errors.append(f"tracking failed ({exc.__class__.__name__}), chunk blocked")
                for i, f in enumerate(buf):
                    slate(f, i == 0)
                buf = []
                return
            if end_frame is not None and end_dets and not end_inside:
                news = [i for i, e in enumerate(end_dets)
                        if e.text and not any(self._same_text(e.text, d.text) for d in start_dets)]
                if news:
                    # back through this chunk first (start keyframe included), then the queue
                    for i, f in enumerate(buf):
                        pending.append([f, per[i], i == 0, None, f.frame_id in cut_ids])
                    propagate_back(grays[-1], end_dets, news)
                    buf = []
                    drain(lookahead)
                    track_ms = (time.perf_counter() - t) * 1000
                    tim["tracking"].append(track_ms)
                    return
            for i, f in enumerate(buf):
                pending.append([f, per[i], i == 0 or (end_inside and i == len(buf) - 1), None, f.frame_id in cut_ids])
            tim["tracking"].append((time.perf_counter() - t) * 1000)
            buf = []
            drain(lookahead)

        frames_it = iter(source.frames())
        try:
            while True:
                with PROFILER.stage("io.decode"):
                    frame = next(frames_it, None)
                if frame is None:
                    break
                if cancel and cancel():
                    rep.cancelled = True
                    break
                rep.frames_in += 1
                # One GiB for BGR + gray buffered frames, including a chunk and its anchor.
                capacity = min(256, (1 << 30) // (4 * frame.size[0] * frame.size[1]))
                if capacity < 3:
                    raise MemoryError("frame exceeds video budget")
                chunk_limit = min(self.k, capacity - 2)
                lookahead = min(lookahead, capacity - chunk_limit - 1)
                t_an = time.perf_counter()
                sig = self._signature(frame.image)
                cut = self._is_cut(prev, frame, prev_sig, sig)
                small = self._small(frame.image)
                motion = float(np.mean(np.abs(small - prev_small))) if (
                    prev_small is not None and prev_small.shape == small.shape) else 0.0
                # Recorders repeat frames (variable rate): a frame within codec noise of the
                # previous one, checked on every pixel, gets the previous protected output.
                dup = (prev is not None and not cut and motion < 0.3 and prev.size == frame.size
                       and int(cv2.absdiff(frame.image, prev.image).max()) <= self.dup_tolerance)
                PROFILER.add("frame.change_detection", (time.perf_counter() - t_an) * 1000)
                if dup:
                    dup_ids.add(frame.frame_id)
                    rep.duplicates += 1
                if self.emergency:
                    slate(frame, False)
                elif not buf:
                    buf = [frame]
                    start_dets = ocr(frame)
                elif cut:
                    cut_ids.add(frame.frame_id)
                    self._fonts.clear()  # styles never carry across a cut
                    if self._inc is not None:
                        self._inc.reset()
                    self._col_style.clear()
                    if self.sprites is not None:
                        self.sprites.clear()
                    if len(rep.cuts) == 4096:
                        del rep.cuts[0]
                    rep.cuts.append(frame.frame_id)
                    last = buf[-1]
                    if len(buf) > 1:
                        close_chunk(last, ocr(last), end_inside=True)
                    else:
                        close_chunk(None, None, end_inside=False)
                    buf = [frame]
                    start_dets = ocr(frame)
                elif len(buf) >= chunk_limit or (not dup and motion > self.motion_threshold):
                    if frame.frame_id - buf[0].frame_id < self.k:
                        rep.motion_keyframes += 1
                    dets_b = ocr(frame)
                    close_chunk(frame, dets_b, end_inside=False)
                    buf = [frame]
                    start_dets = dets_b
                else:
                    buf.append(frame)
                rep.max_buffered = max(rep.max_buffered, len(buf) + len(pending))
                prev, prev_sig, prev_small = frame, sig, small
            if buf and not rep.cancelled:
                last = buf[-1]
                if len(buf) > 1:
                    close_chunk(last, ocr(last), end_inside=True)
                else:
                    close_chunk(None, None, end_inside=False)
            if not rep.cancelled:
                drain(0)
        finally:
            source.close()
            sink.close()
        rep.wall_s = round(time.perf_counter() - t_start, 3)
        rep.processed_fps = round(rep.frames_out / rep.wall_s, 2) if rep.wall_s > 0 else 0.0
        rep.timings_ms = {k: _stats(v) for k, v in tim.items()}
        rep.peak_memory_mb = _peak_working_set_mb()
        return rep
