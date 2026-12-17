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


def decide(frame: Frame, history: tuple[Analysis, ...], gap: float) -> Decision:
    before = next((a for a in reversed(history) if a.frame.frame_id <= frame.frame_id), None)
    if before is None:
        return Decision(State.BLOCKED)
    exact = before.frame.frame_id == frame.frame_id
    if exact and before.frame is not frame:
        return Decision(State.BLOCKED)
    after = before if exact else next((a for a in history if a.frame.frame_id > frame.frame_id), None)
    if (after is None or not before.complete or not after.complete or before.frame.size != frame.size or after.frame.size != frame.size
            or not 0 <= frame.pts_ms - before.frame.pts_ms <= gap * 1000
            or not 0 <= after.frame.pts_ms - frame.pts_ms <= gap * 1000):
        return Decision(State.BLOCKED)
    if any(a.frame.size != frame.size for a in history
           if before.frame.frame_id <= a.frame.frame_id <= after.frame.frame_id):
        return Decision(State.BLOCKED)
    masks = tuple(dict.fromkeys(before.rects + after.rects))
    if any(r.is_empty or r.clip(*frame.size) != r for r in masks):
        return Decision(State.BLOCKED)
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
        # Only exact analyses may release independently confirmed UI; all other
        # regions (including overlapping masks) retain their protection.
        masks = tuple(r for r, s in zip(before.rects, before.states) if s != RegionState.CONFIRMED_UI)
    return Decision(State.MASKED if masks else State.CLEAR, before, masks, None if exact else after,
                    tuple(verified))


def propagate(anchor: Analysis, frame: Frame, kind: str) -> list[Rect]:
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
                track = tracker.step(tracker.start(old, group), old, new, group)
                if not track.lost:
                    # Panels may rotate. Require local confirmation for each projected line.
                    for r, pred in zip(group, track.rects):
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
        return result
    if kind in ("panel", "menu"):
        tracker = PlanarTracker()
        track = tracker.step(tracker.start(old, rects), old, new, rects)
        if not track.lost:
            return track.rects
    matcher = TemplateTracker(min_score=0.8)
    return [t.rect for r in rects if (t := matcher.step(matcher.start(old, r), new)).lost is False]


def compose(frame: Frame, decision: Decision, kind: str) -> tuple[State, np.ndarray | None]:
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
                return State.BLOCKED, None
            # A mask following glyph contours can itself spell the label. Cover
            # whole coarse cells, including a halo, regardless of stroke colour.
            h, w = changed.shape
            step = min(48, max(8, h // 12))
            pooled = cv2.dilate(changed, np.ones((step, step), np.uint8), anchor=(0, 0),
                                borderType=cv2.BORDER_CONSTANT, borderValue=0)[::step, ::step]
            changed = cv2.resize(pooled, (pooled.shape[1]*step, pooled.shape[0]*step),
                                 interpolation=cv2.INTER_NEAREST)[:h, :w]
            if cv2.countNonZero(changed) > changed.size * .65:
                return State.BLOCKED, None
            masks.extend(propagate(anchor, frame, kind))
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
        for region, tile in origin.tiles:
            if any(not region.intersection(r).is_empty for r in painted):
                continue
            sl = region.to_slices()
            # A mask is never removed: only substitute fully synthetic pixels.
            # Motion elsewhere in a coarse cell must not discard a stable label.
            if origin.frame is not frame:
                historical = origin is not anchor and origin is not decision.future
                if historical:
                    if not any(r.intersection(region).area >= .85*max(r.area, region.area)
                               for r in decision.masks):
                        continue
                elif abs(origin.frame.pts_ms-frame.pts_ms) > 250:
                    continue
                ref, current = origin.frame.image[sl], frame.image[sl]
                if not np.array_equal(ref, current):
                    if (to_gray(ref).std() < 12 or max(cv2.mean(cv2.absdiff(ref, current))) > 6 or
                            not cv2.matchTemplate(current, ref, cv2.TM_CCOEFF_NORMED)[0, 0] >= .97):
                        continue
            if any(r not in origin.rects and 0 < r.intersection(region).area < .85*max(r.area, region.area)
                   for r in masks):
                continue
            out[sl] = tile
            painted.append(region)
            replaced = True
    if replaced:
        return State.REPLACED, out
    return (State.MASKED if masks or changed is not None else State.CLEAR), out
