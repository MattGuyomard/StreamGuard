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


@dataclass(frozen=True)
class Decision:
    state: State
    anchor: Analysis | None = None
    masks: tuple[Rect, ...] = ()


def decide(frame: Frame, history: tuple[Analysis, ...], gap: float) -> Decision:
    before = next((a for a in reversed(history) if a.frame.frame_id <= frame.frame_id), None)
    if before is None:
        return Decision(State.BLOCKED)
    exact = before.frame.frame_id == frame.frame_id
    if exact and before.frame is not frame:
        return Decision(State.BLOCKED)
    after = before if exact else next((a for a in history if a.frame.frame_id > frame.frame_id), None)
    if (after is None or before.frame.size != frame.size or after.frame.size != frame.size
            or not 0 <= frame.pts_ms - before.frame.pts_ms <= gap * 1000
            or not 0 <= after.frame.pts_ms - frame.pts_ms <= gap * 1000):
        return Decision(State.BLOCKED)
    if any(a.frame.size != frame.size for a in history
           if before.frame.frame_id <= a.frame.frame_id <= after.frame.frame_id):
        return Decision(State.BLOCKED)
    masks = tuple(dict.fromkeys(before.rects + after.rects))
    if any(r.is_empty or r.clip(*frame.size) != r for r in masks):
        return Decision(State.BLOCKED)
    return Decision(State.MASKED if masks else State.CLEAR, before, masks)


def propagate(anchor: Analysis, frame: Frame, kind: str) -> list[Rect]:
    if not anchor.rects or kind == "hud":
        return []
    old, new = to_gray(anchor.frame.image), to_gray(frame.image)
    rects = list(anchor.rects)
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
            changed = pooled.repeat(step, axis=0).repeat(step, axis=1)[:h, :w]
            if cv2.countNonZero(changed) > changed.size * .65:
                return State.BLOCKED, None
            masks.extend(propagate(anchor, frame, kind))
        else:
            changed = None
    out = frame.image.copy()
    if changed is not None:
        out[changed != 0] = OPAQUE_BGR
    for r in masks:
        out[r.pad(max(4, r.h // 2)).clip(*frame.size).to_slices()] = OPAQUE_BGR
    replaced = False
    for region, tile in anchor.tiles:
        sl = region.to_slices()
        if changed is not None and cv2.countNonZero(changed[sl]):
            continue
        if any(r not in anchor.rects and not r.intersection(region).is_empty for r in masks):
            continue
        out[sl] = tile
        replaced = True
    if replaced:
        return State.REPLACED, out
    return (State.MASKED if masks or changed is not None else State.CLEAR), out
