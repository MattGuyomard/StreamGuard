"""One immutable publication decision per frame. Tracking can only add masks."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import cv2
import numpy as np

from streamguard.core.geometry import Rect
from streamguard.privacy.failsafe import OPAQUE_BGR
from streamguard.video.frames import Frame
from streamguard.video.tracker import PlanarTracker, TemplateTracker, to_gray


class RegionState(Enum):
    DETECTED = "detected"
    PROVISIONAL = "provisional"
    READING = "reading"
    NON_SENSITIVE = "non_sensitive"
    CONFIRMED_UI = "confirmed_ui"
    SENSITIVE = "sensitive"
    READY = "ready"
    UNCERTAIN = "uncertain"


class State(Enum):
    BLOCKED = "blocked"
    CLEAR = "clear"
    MASKED = "masked"
    REPLACED = "replaced"


@dataclass(frozen=True)
class Analysis:
    frame: Frame
    rects: tuple[Rect, ...]
    # Only independently verified, fully cleared replacement tiles.
    tiles: tuple[tuple[Rect, np.ndarray], ...] = ()
    states: tuple[RegionState, ...] = ()
    complete: bool = True


@dataclass(frozen=True)
class Decision:
    state: State
    anchor: Analysis | None = None
    masks: tuple[Rect, ...] = ()
    future: Analysis | None = None
    verified: tuple[Analysis, ...] = ()
    reason: str = ''


def decide(frame: Frame, history: tuple[Analysis, ...], gap: float) -> Decision:
    before = next((a for a in reversed(history) if a.frame.frame_id <= frame.frame_id), None)
    if before is None:
        return Decision(State.BLOCKED, reason='no_past')
    exact = before.frame.frame_id == frame.frame_id
    if exact and before.frame is not frame:
        return Decision(State.BLOCKED, reason='identity')
    after = before if exact else next((a for a in history if a.frame.frame_id > frame.frame_id), None)
    if after is None:
        return Decision(State.BLOCKED, reason='no_future')
    if not before.complete or not after.complete:
        return Decision(State.BLOCKED, reason='unknown_coverage')
    if before.frame.size != frame.size or after.frame.size != frame.size:
        return Decision(State.BLOCKED, reason='resize')
    if (not 0 <= frame.pts_ms - before.frame.pts_ms <= gap * 1000
            or not 0 <= after.frame.pts_ms - frame.pts_ms <= gap * 1000):
        return Decision(State.BLOCKED, reason='temporal_gap')
    if any(a.frame.size != frame.size for a in history
           if before.frame.frame_id <= a.frame.frame_id <= after.frame.frame_id):
        return Decision(State.BLOCKED, reason='resize')
    masks = tuple(dict.fromkeys(before.rects + after.rects))
    if any(r.is_empty or r.clip(*frame.size) != r for r in masks):
        return Decision(State.BLOCKED, reason='invalid_mask')
    # Revisit a small, time-bounded history of verified plates. Recognition can
    # lag the detector. A fresh detection and a local pixel check are mandatory.
    verified = []
    for a in reversed(history):
        if a.frame.frame_id >= before.frame.frame_id:
            continue
        if not a.complete or a.frame.size != frame.size or frame.pts_ms-a.frame.pts_ms > min(450, gap*1000):
            break
        if a.tiles:
            verified.append(a)
            if len(verified) == 4:
                break
    if exact and len(before.states) == len(before.rects):
        # Exact analyses may release independently confirmed UI. All other
        # regions (including overlapping masks) retain their protection.
        masks = tuple(r for r, s in zip(before.rects, before.states) if s != RegionState.CONFIRMED_UI)
    elif not exact and len(before.states) == len(before.rects) and len(after.states) == len(after.rects):
        # A moving background never certifies a label. Require matching UI decisions
        # on both sides, identical geometry and identical pixels on this frame.
        public = {r for r, s in zip(before.rects, before.states) if s == RegionState.CONFIRMED_UI}
        public &= {r for r, s in zip(after.rects, after.states) if s == RegionState.CONFIRMED_UI}
        for entry in (before, after):
            public.difference_update(r for r, s in zip(entry.rects, entry.states) if s != RegionState.CONFIRMED_UI)
        for r in public:
            sl = r.to_slices()
            if (np.array_equal(before.frame.image[sl], frame.image[sl])
                    and np.array_equal(after.frame.image[sl], frame.image[sl])):
                masks = tuple(other for other in masks if other != r)
    return Decision(State.MASKED if masks else State.CLEAR, before, masks, None if exact else after,
                    tuple(verified))


def propagate(anchor: Analysis, frame: Frame, kind: str, events=None) -> list[Rect]:
    if not anchor.rects or kind == "hud":
        return []
    old, new = to_gray(anchor.frame.image), to_gray(frame.image)
    rects = list(anchor.rects)
    if kind == "auto":
        # Separate fixed HUD, jointly moving aligned rows and isolated labels.
        # A giant false positive (e.g. lane marking) stays masked. Do not spend
        # a full-frame search on it: every changed cell is already covered.
        moving = [r for r in rects if r.h <= 96 and r.area <= 32768
                  and not np.array_equal(old[r.to_slices()], new[r.to_slices()])]
        groups = []
        for r in sorted(moving, key=lambda b: b.y):
            for group in groups:
                last = group[-1]
                if abs(r.x-last.x) <= max(r.h, last.h) and r.y-last.y < 4*max(last.h, r.h):
                    group.append(r)
                    break
            else:
                groups.append([r])
        result = []
        tracker = PlanarTracker()
        matcher = TemplateTracker(min_score=.8)
        for group in groups:
            if len(group) >= 3:
                # Limit corner extraction and both LK pyramids to this panel.
                # All original masks and all changed cells are still mandatory.
                bounds = group[0]
                for r in group[1:]:
                    bounds = bounds.union(r)
                roi = bounds.pad(max(96, 4*max(r.h for r in group))).clip(*frame.size)
                local = [Rect(r.x-roi.x, r.y-roi.y, r.w, r.h) for r in group]
                a, b = old[roi.to_slices()], new[roi.to_slices()]
                track = tracker.step(tracker.start(a, local), a, b, local)
                if track.lost and events is not None:
                    events['panel_lost'] += 1
                if not track.lost:
                    # Panels may rotate. Require local confirmation for each projected line.
                    for r, p in zip(group, track.rects):
                        pred = Rect(p.x+roi.x, p.y+roi.y, p.w, p.h)
                        if (pred.is_empty or pred.clip(*frame.size) != pred
                                or pred.w > r.w*2 or pred.h > r.h*2):
                            continue
                        patch = cv2.resize(old[r.to_slices()], (pred.w, pred.h))
                        target = new[pred.to_slices()]
                        if target.shape == patch.shape and cv2.matchTemplate(
                                target, patch, cv2.TM_CCOEFF_NORMED)[0, 0] >= .75:
                            result.append(pred)
                    continue
            for r in group:
                t = matcher.step(matcher.start(old, r), new)
                if not t.lost:
                    result.append(t.rect)
                elif events is not None:
                    events['tracking_lost'] += 1
        return result
    if kind in ("panel", "menu"):
        tracker = PlanarTracker()
        track = tracker.step(tracker.start(old, rects), old, new, rects)
        if not track.lost:
            return track.rects
    matcher = TemplateTracker(min_score=0.8)
    return [t.rect for r in rects if (t := matcher.step(matcher.start(old, r), new)).lost is False]


def compose(frame: Frame, decision: Decision, kind: str, events=None, placements=None) -> tuple[State, np.ndarray | None]:
    anchor = decision.anchor
    if anchor is None or decision.state is State.BLOCKED:
        return State.BLOCKED, None
    masks = list(decision.masks)
    changed = None
    if frame.frame_id != anchor.frame.frame_id:
        # Never infer absence of a transient label from two empty OCR results.
        # Compare all channels at native resolution, including one-frame changes.
        diff = cv2.absdiff(anchor.frame.image, frame.image)
        changed = cv2.bitwise_not(cv2.inRange(diff, (0, 0, 0), (0, 0, 0)))
        if cv2.countNonZero(changed):
            changed = cv2.dilate(changed, np.ones((9, 9), np.uint8))
            if cv2.countNonZero(changed) > changed.size * .65:
                if events is not None:
                    events['motion_dense'] += 1
                return State.BLOCKED, None
            # A mask following glyph contours can itself spell the label. Cover
            # whole coarse cells, including a halo, regardless of stroke colour.
            h, w = changed.shape
            step = min(24 if kind == 'auto' else 48, max(8, h // 12))
            pooled = cv2.dilate(changed, np.ones((step, step), np.uint8), anchor=(0, 0),
                                borderType=cv2.BORDER_CONSTANT, borderValue=0)[::step, ::step]
            changed = cv2.resize(pooled, (pooled.shape[1]*step, pooled.shape[0]*step),
                                 interpolation=cv2.INTER_NEAREST)[:h, :w]
            if cv2.countNonZero(changed) > changed.size * .65:
                if events is not None:
                    events['motion_cells'] += 1
                return State.BLOCKED, None
            if events is not None:
                events['local_change'] += 1
            masks.extend(propagate(anchor, frame, kind, events))
        else:
            changed = None
    if changed is None:
        out = frame.image.copy()
    else:
        out = np.empty_like(frame.image)
        cv2.rectangle(out, (0, 0), (w-1, h-1), OPAQUE_BGR, cv2.FILLED)
        cv2.copyTo(frame.image, cv2.bitwise_not(changed), out)
    for r in masks:
        out[r.pad(max(4, r.h // 2)).clip(*frame.size).to_slices()] = OPAQUE_BGR
    replaced = False
    painted = []
    for origin in (anchor, decision.future, *decision.verified):
        if origin is None:
            continue
        source_rects = set(origin.rects) if origin.tiles else set()
        for region, tile in origin.tiles:
            if any(not region.intersection(r).is_empty for r in painted):
                continue
            sl = region.to_slices()
            # A mask is never removed: only substitute fully synthetic pixels.
            # Motion elsewhere in a coarse cell must not discard a stable label.
            if origin.frame is not frame:
                historical = origin is not anchor and origin is not decision.future
                if historical:
                    if not any(r.x < region.x2 and region.x < r.x2 and r.y < region.y2 and region.y < r.y2
                               and r.intersection(region).area >= .85*max(r.area, region.area)
                               for r in decision.masks):
                        continue
                elif abs(origin.frame.pts_ms-frame.pts_ms) > 250:
                    continue
                ref, current = origin.frame.image[sl], frame.image[sl]
                if not np.array_equal(ref, current):
                    if (to_gray(ref).std() < 12 or max(cv2.mean(cv2.absdiff(ref, current))) > 6 or
                            not cv2.matchTemplate(current, ref, cv2.TM_CCOEFF_NORMED)[0, 0] >= .97):
                        continue
            if any(r not in source_rects and r.x < region.x2 and region.x < r.x2
                   and r.y < region.y2 and region.y < r.y2
                   and r.intersection(region).area < .85*max(r.area, region.area)
                   for r in masks):
                continue
            out[sl] = tile
            painted.append(region)
            if placements is not None:
                placements.append(region)
            replaced = True
    if replaced:
        return State.REPLACED, out
    return (State.MASKED if masks or changed is not None else State.CLEAR), out
