"""Camera and scene motion compensation for the publication guard (v0.8.3, D068).

The guard compared an output frame with its analysed anchor pixel by pixel, with zero
tolerance: a camera rotation changed almost every pixel and blanked the frame although
nothing new appeared. One global homography does not fix this in 3D games (measured:
38-48 % RANSAC inliers, residual 69 % instead of 76 %): depth, parallax, moving objects.

Here the nearest analysed frame is aligned to the output frame with dense optical flow
(OpenCV DIS, estimated on a 1/4 grey image). A pixel is *explained* when it matches the
analysed frame
- in place, every channel within ``TOL`` (fixed HUD, compression noise), or
- along the flow, on 2x2 block extrema: the block's per-channel max/min stay inside the
  flow-aligned reference max/min of a ~6 px neighbourhood, +/- ``TOL_MOVE`` (scenery, objects
  at any depth). Lighting changes are absorbed by a smooth, low-frequency offset only
  when the first pass would blank the frame.
Unexplained pixels are residual change and keep every existing protection (dilation,
coarse opaque cells, dense-change blanking at 65 %, thresholds unchanged).

Privacy argument: an explained pixel reproduces, within the tolerance, content of an
analysed frame. Pixels whose flow source lies inside a region detected in that frame are
returned as ``carried`` and painted opaque, so a tracked label stays covered where it
moved. New text, a label that appears, a scene cut, anything the smooth flow cannot
reproduce stays residual. Known limit: on dense, high-contrast texture a new stroke can
fall inside the local reference range of its neighbourhood.
"""
from __future__ import annotations

import threading
import cv2
import numpy as np

from streamguard.core.geometry import Rect
from streamguard.core.profiling import PROFILER

SCALE = 4   # flow is estimated on a 1/4 grey image
TOL = 6    # in place, per channel (0-255): compression noise on fixed content, not faint text
TOL_MOVE = 12  # along the flow: resampling and texture noise of moving scenery

PHOTOMETRIC = True
LIGHT_KERNEL = 9  # box size on the 1/4 image (~36 px at full resolution)

_local = threading.local()


def relight(ref_aligned: np.ndarray, frame: np.ndarray) -> np.ndarray:
    """Add the smooth, low-frequency colour difference (lighting, fades, exposure).

    The correction is a blurred quarter-resolution offset: it follows illumination but
    cannot reproduce thin glyph strokes, which stay as residual change."""
    h, w = frame.shape[:2]
    size = (w // SCALE, h // SCALE)
    a = cv2.resize(frame, size, interpolation=cv2.INTER_AREA).astype(np.int16)
    b = cv2.resize(ref_aligned, size, interpolation=cv2.INTER_AREA).astype(np.int16)
    off = cv2.blur(a - b, (LIGHT_KERNEL, LIGHT_KERNEL))  # int16, smooth
    pos = cv2.resize(np.clip(off, 0, 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_LINEAR)
    neg = cv2.resize(np.clip(-off, 0, 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_LINEAR)
    return cv2.subtract(cv2.add(ref_aligned, pos), neg)


def _dis():
    if not hasattr(_local, "dis"):
        _local.dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    return _local.dis


def _grid(w: int, h: int):
    key = (w, h)
    if getattr(_local, "grid_key", None) != key:
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        _local.grid_key, _local.grid = key, (gx, gy)
    return _local.grid


_cache: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
_cache_lock = threading.Lock()


def views(img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(grey, 1/4 grey) of an image; analysed references are cached (by identity)."""
    with _cache_lock:
        for src, g, sm in _cache:
            if src is img:
                return g, sm
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    sm = cv2.resize(g, (g.shape[1] // SCALE, g.shape[0] // SCALE), interpolation=cv2.INTER_AREA)
    with _cache_lock:
        _cache.append((img, g, sm))
        del _cache[:-16]
    return g, sm


def in_place(ref: np.ndarray, frame: np.ndarray, tol: int = TOL) -> np.ndarray:
    return cv2.inRange(cv2.absdiff(ref, frame), (0, 0, 0), (tol, tol, tol))


def region_mask(size_hw, rects, pad=True) -> np.ndarray:
    m = np.zeros(size_hw, np.uint8)
    h, w = size_hw
    for r in rects:
        q = r.pad(max(4, r.h // 2)).clip(w, h) if pad else r.clip(w, h)
        if not q.is_empty:
            m[q.to_slices()] = 255
    return m


SKIP_CELLS = .04  # v0.8.4: skip the flow when <= 4 % of 24-px cells changed in place
POOL = 2  # moving content is compared on 2x2 block extrema (see compensate_pooled)


def pools(img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-channel (max, min) of each POOLxPOOL block: a thin stroke keeps its full
    contrast in one of them, unlike an averaged downscale."""
    h, w = img.shape[:2]
    k = np.ones((POOL, POOL), np.uint8)
    size = (w // POOL, h // POOL)
    hi = cv2.resize(cv2.dilate(img, k, anchor=(0, 0)), size, interpolation=cv2.INTER_NEAREST)
    lo = cv2.resize(cv2.erode(img, k, anchor=(0, 0)), size, interpolation=cv2.INTER_NEAREST)
    return hi, lo


_pcache: list[tuple[np.ndarray, tuple]] = []


def ref_pools(img: np.ndarray):
    with _cache_lock:
        for src, v in _pcache:
            if src is img:
                return v
    v = pools(img)
    with _cache_lock:
        _pcache.append((img, v))
        del _pcache[:-16]
    return v


def compensate_pooled(frame: np.ndarray, ref: np.ndarray, ref_rects, tol: int = TOL_MOVE,
                      photometric: bool | None = None, frame_views=None, frame_pools=None):
    """Same contract as ``compensate``; the moving comparison runs on 2x2 block extrema.

    A frame block is explained when its per-channel maximum does not exceed the
    flow-aligned reference maximum of the surrounding blocks (+tol) and its minimum is
    not below their minimum (-tol). Every full-resolution pixel of an explained block is
    therefore inside the reference range of a ~6 px neighbourhood of its flow source.
    In-place pixels are still compared one by one at full resolution."""
    h, w = frame.shape[:2]
    with PROFILER.stage("motion.in_place"):
        still = in_place(ref, frame, TOL)
    if SKIP_CELLS:
        # v0.8.4 adaptive: when almost nothing moved, skip the flow. Unexplained pixels
        # then all become opaque residual cells: never less protection than the flow.
        cells = cv2.resize(cv2.bitwise_not(still), (max(1, w // 24), max(1, h // 24)),
                           interpolation=cv2.INTER_AREA)
        if cv2.countNonZero(cells) <= cells.size * SKIP_CELLS:
            PROFILER.add("motion.skipped", 0.0)
            return still, None, 0.0, 0.0
    with PROFILER.stage("motion.views"):
        fg, fs = frame_views or views(frame)
        rg, rs = views(ref)
    with PROFILER.stage("motion.dis"):
        flow = _dis().calc(fs, rs, None)
    t_remap = PROFILER.stage("motion.remap_compare")
    t_remap.__enter__()
    sh, sw = fs.shape
    gx, gy = _grid(sw, sh)
    f = SCALE / POOL
    hw, hh = w // POOL, h // POOL
    mx = cv2.resize((gx + flow[..., 0] + .5) * f - .5, (hw, hh), interpolation=cv2.INTER_LINEAR)
    my = cv2.resize((gy + flow[..., 1] + .5) * f - .5, (hw, hh), interpolation=cv2.INTER_LINEAR)
    valid = cv2.compare(mx, 0, cv2.CMP_GE) & cv2.compare(mx, hw - 1, cv2.CMP_LE) \
        & cv2.compare(my, 0, cv2.CMP_GE) & cv2.compare(my, hh - 1, cv2.CMP_LE)
    rhi, rlo = ref_pools(ref)
    fhi, flo = frame_pools or pools(frame)
    # v0.8.4: fixed-point maps (1/32 px), converted once and shared by both remaps.
    m1, m2 = cv2.convertMaps(mx, my, cv2.CV_16SC2)
    whi = cv2.remap(rhi, m1, m2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    wlo = cv2.remap(rlo, m1, m2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    if PHOTOMETRIC if photometric is None else photometric:
        PROFILER.add("motion.photometric", 0.0)
        mid = cv2.addWeighted(fhi, .5, flo, .5, 0)
        ref_mid = cv2.addWeighted(whi, .5, wlo, .5, 0)
        corrected = relight(ref_mid, mid)
        delta_pos = cv2.subtract(corrected, ref_mid)
        delta_neg = cv2.subtract(ref_mid, corrected)
        whi = cv2.subtract(cv2.add(whi, delta_pos), delta_neg)
        wlo = cv2.subtract(cv2.add(wlo, delta_pos), delta_neg)
    k = np.ones((3, 3), np.uint8)
    t = (tol, tol, tol, 0)
    hi_env = cv2.add(cv2.dilate(whi, k), t)
    lo_env = cv2.subtract(cv2.erode(wlo, k), t)
    bad = cv2.bitwise_or(cv2.compare(fhi, hi_env, cv2.CMP_GT), cv2.compare(flo, lo_env, cv2.CMP_LT))
    bad = cv2.compare(cv2.cvtColor(bad, cv2.COLOR_BGR2GRAY), 0, cv2.CMP_GT)  # any channel
    ok_half = cv2.bitwise_and(cv2.bitwise_not(bad), cv2.erode(valid, k))
    ok = cv2.resize(ok_half, (hw * POOL, hh * POOL), interpolation=cv2.INTER_NEAREST)
    if ok.shape != still.shape:
        ok = cv2.copyMakeBorder(ok, 0, h - ok.shape[0], 0, w - ok.shape[1], cv2.BORDER_CONSTANT, value=0)
    explained = cv2.bitwise_or(still, ok)
    t_remap.__exit__(None, None, None)
    carried = None
    t_carry = PROFILER.stage("motion.carry")
    t_carry.__enter__()
    if ref_rects:
        # v0.8.4: regions rasterised directly at flow resolution, rounded outwards
        # (identical to INTER_AREA > 0 of the full-resolution mask).
        small = np.zeros((sh, sw), np.uint8)
        for r in ref_rects:
            q = r.pad(max(4, r.h // 2)).clip(w, h)
            if not q.is_empty:
                small[q.y // SCALE:-(-q.y2 // SCALE), q.x // SCALE:-(-q.x2 // SCALE)] = 255
        small = cv2.remap(small, gx + flow[..., 0], gy + flow[..., 1],
                          cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT)
        small = cv2.dilate(small, k)
        carried = cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)
        carried = cv2.bitwise_and(carried, cv2.bitwise_not(still))
    t_carry.__exit__(None, None, None)
    return explained, carried, float(np.mean(np.abs(flow))) * SCALE, float(np.abs(flow).max()) * SCALE
