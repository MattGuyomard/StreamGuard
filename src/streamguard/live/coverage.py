"""One immutable publication decision per frame. Tracking can only add masks."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import cv2
import numpy as np

from streamguard.core.geometry import Rect
from streamguard.live import motion as gm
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
    public: tuple[Rect, ...] = ()  # confirmed public interface regions (v0.8.3)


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
    public_regions: tuple[Rect, ...] = ()
    if exact and len(before.states) == len(before.rects):
        # Exact analyses may release independently confirmed UI. All other
        # regions (including overlapping masks) retain their protection.
        masks = tuple(r for r, s in zip(before.rects, before.states) if s != RegionState.CONFIRMED_UI)
        public_regions = tuple(r for r, s in zip(before.rects, before.states) if s == RegionState.CONFIRMED_UI)
    elif not exact and len(before.states) == len(before.rects) and len(after.states) == len(after.rects):
        # A moving background never certifies a label. Require matching UI decisions
        # on both sides, identical geometry and identical pixels on this frame.
        public = {r for r, s in zip(before.rects, before.states) if s == RegionState.CONFIRMED_UI}
        public &= {r for r, s in zip(after.rects, after.states) if s == RegionState.CONFIRMED_UI}
        for entry in (before, after):
            public.difference_update(r for r, s in zip(entry.rects, entry.states) if s != RegionState.CONFIRMED_UI)
        public_regions = tuple(public)
        for r in public:
            sl = r.to_slices()
            # v0.8.3: same pixels within the compression tolerance (all channels,
            # every pixel), not bit-identical: re-encoded video never is.
            if (cv2.countNonZero(cv2.bitwise_not(gm.in_place(before.frame.image[sl], frame.image[sl]))) == 0
                    and cv2.countNonZero(cv2.bitwise_not(gm.in_place(after.frame.image[sl], frame.image[sl]))) == 0):
                masks = tuple(other for other in masks if other != r)
    return Decision(State.MASKED if masks else State.CLEAR, before, masks, None if exact else after,
                    tuple(verified), public=public_regions)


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


def geometry_key(frame: Frame, decision: Decision) -> tuple:
    """Everything ``motion`` depends on (recognition upgrades never change it)."""
    a, f = decision.anchor, decision.future
    return (frame.frame_id, a.frame.frame_id if a else None, a.rects if a else None,
            f.frame.frame_id if f else None, f.rects if f else None)


def motion_key(frame: Frame, decision: Decision) -> tuple:
    """Everything ``base`` depends on."""
    return geometry_key(frame, decision) + (decision.masks, decision.public)


def motion(frame: Frame, decision: Decision, kind: str, events=None, compensate: bool = True):
    """Residual-change analysis of a non-analysed frame.

    Returns (blocked, changed, carry, extra_masks): ``changed`` are opaque coarse cells
    (None when nothing changed), ``carry`` the transported regions."""
    anchor = decision.anchor
    masks: list[Rect] = []
    changed = None
    carry = None  # pixels whose motion source is a detected region: always opaque
    if frame.frame_id != anchor.frame.frame_id:
        # Never infer absence of a transient label from two empty OCR results.
        # Compare all channels at native resolution, including one-frame changes.
        if compensate:
            # v0.8.3: a pixel is unchanged when an analysed frame (anchor or the next
            # analysis) explains it in place (HUD) or after global camera motion
            # (background). Every region of those analyses follows the same transform.
            fviews = gm.views(frame.image)
            fpools = gm.pools(frame.image)
            refs = [o for o in (anchor, decision.future) if o is not None]
            refs.sort(key=lambda o: abs(o.frame.frame_id - frame.frame_id))
            explained = None
            # Stage 1: nearest analysed frame. Stage 2 (only when stage 1 would blank the
            # frame): lighting correction and the other neighbour (disocclusions).
            for stage, (origin, light) in enumerate([(refs[0], False)] + [(o, True) for o in refs]):
                if stage == 1:
                    probe = cv2.dilate(cv2.bitwise_not(explained), np.ones((9, 9), np.uint8))
                    if cv2.countNonZero(probe) <= probe.size * .65:
                        break
                    if events is not None:
                        events['motion_stage2'] += 1
                ex, carried, shift = gm.compensate_pooled(frame.image, origin.frame.image, origin.rects,
                                                          photometric=light, frame_views=fviews,
                                                          frame_pools=fpools)
                explained = ex if explained is None else cv2.bitwise_or(explained, ex)
                if carried is not None:
                    carry = carried if carry is None else cv2.bitwise_or(carry, carried)
                if events is not None and stage == 0 and shift > 2:
                    events['motion_compensated'] += 1
            changed = cv2.bitwise_not(explained)
        else:
            diff = cv2.absdiff(anchor.frame.image, frame.image)
            changed = cv2.bitwise_not(cv2.inRange(diff, (0, 0, 0), (0, 0, 0)))
        if cv2.countNonZero(changed):
            changed = cv2.dilate(changed, np.ones((9, 9), np.uint8))
            if cv2.countNonZero(changed) > changed.size * .65:
                if events is not None:
                    events['motion_dense'] += 1
                return True, None, None, []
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
                return True, None, None, []
            if events is not None:
                events['local_change'] += 1
            if not compensate:
                masks.extend(propagate(anchor, frame, kind, events))
            # With compensation, tracking is implied: a pixel is published only when it
            # matches an analysed frame in place (its regions cover it there) or along the
            # flow from outside every region (``carry`` masks the rest). Residual cells
            # cover anything unexplained, including a label the flow cannot follow.
        else:
            changed = None
    return False, changed, carry, masks


def base(frame: Frame, decision: Decision, kind: str, events=None, compensate: bool = True,
         motion_result=None, out_motion: list | None = None):
    """Protected pixels before alias tiles: (blocked, out, masks, changed_any).

    Depends only on ``motion_key`` (geometry, masks, public regions), so it can be
    prepared ahead of the publication deadline."""
    anchor = decision.anchor
    masks = list(decision.masks)
    if motion_result is None:
        motion_result = motion(frame, decision, kind, events, compensate)
    if out_motion is not None:
        out_motion.append(motion_result)
    blocked, changed, carry, extra = motion_result
    if blocked:
        return True, None, masks, False
    masks.extend(extra)
    if changed is not None:
        h, w = changed.shape
    if carry is not None:
        # Transported regions are opaque like residual cells (one mask, one copy).
        changed = carry if changed is None else cv2.bitwise_or(changed, carry)
        h, w = changed.shape
    if changed is None:
        out = frame.image.copy()
    else:
        out = np.empty_like(frame.image)
        cv2.rectangle(out, (0, 0), (w-1, h-1), OPAQUE_BGR, cv2.FILLED)
        cv2.copyTo(frame.image, cv2.bitwise_not(changed), out)
    for r in masks:
        out[r.pad(max(4, r.h // 2)).clip(*frame.size).to_slices()] = OPAQUE_BGR
    if changed is not None and decision.public:
        # v0.8.3: inside a region confirmed public on both neighbouring analyses, restore
        # only the pixels identical in place (within the compression tolerance) to both
        # analysed frames: they show the confirmed content. Moving scenery behind HUD
        # text, anything new, and any pixel of another (padded) region stay opaque.
        refs = [o.frame.image for o in (anchor, decision.future) if o is not None]
        others = [r.pad(max(4, r.h // 2)).clip(*frame.size) for r in masks]
        for r in decision.public:
            sl = r.to_slices()
            keep = None
            for img in refs:
                m = gm.in_place(img[sl], frame.image[sl])
                keep = m if keep is None else cv2.bitwise_and(keep, m)
            for o in others:
                inter = o.intersection(r)
                if not inter.is_empty:
                    keep[inter.y - r.y:inter.y2 - r.y, inter.x - r.x:inter.x2 - r.x] = 0
            if keep is not None and cv2.countNonZero(keep):
                cv2.copyTo(frame.image[sl], keep, out[sl])
                if events is not None:
                    events['public_restored'] += 1
    return False, out, masks, changed is not None


def compose(frame: Frame, decision: Decision, kind: str, events=None, placements=None,
            compensate: bool = True, motion_result=None, prepared=None) -> tuple[State, np.ndarray | None]:
    anchor = decision.anchor
    if anchor is None or decision.state is State.BLOCKED:
        return State.BLOCKED, None
    if prepared is None:
        prepared = base(frame, decision, kind, events, compensate, motion_result)
    blocked, out, masks, changed_any = prepared
    if blocked:
        return State.BLOCKED, None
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
    return (State.MASKED if masks or changed_any else State.CLEAR), out
