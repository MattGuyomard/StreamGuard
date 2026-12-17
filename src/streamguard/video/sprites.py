"""Replacement sprite cache: render once, composite every frame.

The full replacement of a name (style analysis, removal mask, background reconstruction,
alias rendering, OCR verification) costs tens to hundreds of milliseconds per region. Most
game UI text (HUD, scoreboards, chat) does not change between frames: same pixels, maybe
translated. A sprite stores, for one verified replacement:

* ``source``: the original pixels of the replacement zone (never written to disk),
* ``patch``: the protected pixels of that zone (background rebuilt + alias drawn),
* ``changed``: which pixels of the zone the replacement modified.

On a later frame, the sprite is reused only when the original pixels at the tracked
position still match ``source`` (same text, same style, same background): the output is
then exactly what the full pipeline produced and verified, with no flicker and at a cost
of a few milliseconds. Any mismatch (animated panel, background moving behind the text,
colour change, scale change) is a cache miss: the caller runs the full pipeline, which keeps
its own fallbacks. A sprite is created only from a replacement that passed OCR
verification, so reusing it never shows a replacement that was not checked.

Invalidation: content mismatch (per use), scene cut / resolution change (``clear``),
age limit and LRU capacity.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass

import numpy as np

from streamguard.core.geometry import Rect


@dataclass(slots=True)
class Sprite:
    anchor: Rect  # detection rect when the sprite was made (image coordinates)
    zone: Rect  # sprite rect (image coordinates) when made
    source: np.ndarray  # original BGR pixels of ``zone``
    patch: np.ndarray  # protected BGR pixels of ``zone``
    changed: np.ndarray  # bool, pixels of ``zone`` the replacement modified
    made_at: int  # frame id
    uses: int = 0


class SpriteCache:
    def __init__(self, capacity: int = 256, max_age_frames: int = 600,
                 mean_tol: float = 4.0, p99_tol: float = 28.0, size_tol: int = 2):
        self.capacity = capacity
        self.max_age = max_age_frames
        self.mean_tol = mean_tol  # mean absolute difference (0-255) allowed (codec noise)
        self.p99_tol = p99_tol  # 99th percentile difference allowed
        self.size_tol = size_tol  # px, detection size change allowed (else scale changed)
        self._items: OrderedDict[str, Sprite] = OrderedDict()
        self.max_bytes = 128 << 20
        self.hits = 0
        self.misses = 0

    def __len__(self) -> int:
        return len(self._items)

    def __contains__(self, key: object) -> bool:
        return key in self._items

    def drop(self, key: str) -> None:
        self._items.pop(key, None)

    def clear(self) -> None:
        self._items.clear()

    def put(self, key: str, anchor: Rect, zone: Rect, original: np.ndarray, protected: np.ndarray,
            frame_id: int) -> bool:
        H, W = original.shape[:2]
        z = zone.pad(2).clip(W, H)
        if z.is_empty:
            return False
        src = original[z.to_slices()].copy()
        out = protected[z.to_slices()].copy()
        changed = np.any(src != out, axis=2)
        if not changed.any():
            return False
        self._items[key] = Sprite(anchor, z, src, out, changed, frame_id)
        self._items.move_to_end(key)
        while (len(self._items) > self.capacity or
               sum(s.source.nbytes + s.patch.nbytes + s.changed.nbytes
                   for s in self._items.values()) > self.max_bytes):
            self._items.popitem(last=False)
        return key in self._items

    def match(self, key: str, rect: Rect, image: np.ndarray, frame_id: int) -> tuple[Rect, Sprite] | None:
        """Sprite placement for a detection ``rect`` on ``image`` if the original pixels there
        are still those the sprite was made from; ``None`` otherwise (cache miss)."""
        sp = self._items.get(key)
        if sp is None:
            self.misses += 1
            return None
        if frame_id - sp.made_at > self.max_age or frame_id < sp.made_at:
            del self._items[key]
            self.misses += 1
            return None
        # Tracked boxes carry a little padding: compare centres, and sizes loosely (a real
        # scale change is caught by the pixel comparison below).
        tol = max(self.size_tol, int(0.25 * sp.anchor.h))
        if abs(rect.w - sp.anchor.w) > 2 * tol or abs(rect.h - sp.anchor.h) > tol:
            self.misses += 1
            return None
        H, W = image.shape[:2]
        best = None
        dx0 = int(round(rect.x + rect.w / 2 - (sp.anchor.x + sp.anchor.w / 2)))
        dy0 = int(round(rect.y + rect.h / 2 - (sp.anchor.y + sp.anchor.h / 2)))
        # The detection rect is approximate (tracking/OCR jitter of a pixel or two): try the
        # small neighbourhood and keep the placement whose original pixels match best.
        source16 = sp.source.astype(np.int16)
        for ddy in (0, -1, 1, -2, 2):
            for ddx in (0, -1, 1, -2, 2):
                z = Rect(sp.zone.x + dx0 + ddx, sp.zone.y + dy0 + ddy, sp.zone.w, sp.zone.h)
                if z.x < 0 or z.y < 0 or z.x2 > W or z.y2 > H:
                    continue
                cur = image[z.to_slices()]
                d = np.abs(cur.astype(np.int16) - source16).max(axis=2)
                mean = float(d.mean())
                if best is None or mean < best[0]:
                    best = (mean, z, d)
                if mean < 1.0:
                    break
            if best is not None and best[0] < 1.0:
                break
        if best is None:
            self.misses += 1
            return None
        mean, z, d = best
        if mean > self.mean_tol or float(np.percentile(d, 99)) > self.p99_tol:
            self.misses += 1
            return None
        sp.uses += 1
        self._items.move_to_end(key)
        self.hits += 1
        return z, sp

    @staticmethod
    def paste(out: np.ndarray, z: Rect, sp: Sprite) -> None:
        region = out[z.to_slices()]
        region[sp.changed] = sp.patch[sp.changed]
