"""Hand-labelled 1080p crops. No strings, no calibration input to the engine."""
from collections import Counter
import hashlib
import cv2
from streamguard.core.geometry import Rect
import numpy as np


def regions(clip, i):
    # x, y, width, height. Coordinates on decoded frames, zero-based.
    private, public = [], []
    if clip == "A":
        if 75 <= i <= 110:
            private = [(1707, y, w, 12) for y, w in zip(
                (82, 113, 144, 175, 206, 237, 268, 299), (43, 62, 45, 46, 81, 19, 62, 13))]
        if 135 <= i <= 163 or 196 <= i <= 219:
            for j, width in enumerate((59, 62, 61, 61, 59, 60, 54, 61)):
                x, y = 793 + 118*(j % 5), 559 + 161*(j//5)
                private.extend([(x, y, width, 11), (x, y+14, width, 11)])
            public += [(786, 301, 57, 16), (825, 356, 69, 13), (1120, 356, 55, 13)]
        if i < 123 or 135 <= i <= 163 or 196 <= i <= 219:
            public += [(665, 1050, 109, 18), (785, 1047, 107, 22), (921, 1047, 75, 22),
                       (1042, 1049, 72, 23), (1143, 1048, 109, 23), (879, 71, 160, 26)]
            if i < 123:
                public += [(46, 755, 46, 21), (71, 818, 96, 24)]
    elif clip == "B":
        if i <= 192 or i >= 229:
            private = [(53, 977, 60, 16)]
            public = [(32, 879, 141, 16)]
            if i <= 163 or 177 <= i <= 192 or 229 <= i <= 352:
                public.append((1631, 131, 208, 17))
        if 41 <= i <= 79 or 85 <= i <= 100 or 104 <= i <= 142 or 147 <= i <= 236 or 245 <= i <= 297 or 302 <= i <= 352:
            public.append((1519, 11, 365, 16))
        floating = {118: (930, 368), 119: (930, 368), 120: (913, 365), 121: (861, 357)}
        if i in floating:
            private.append((*floating[i], 80, 17))
    else:
        raise ValueError("unknown clip")
    return private, public


def crop(im, r):
    x, y, w, h = r
    return im[y:y+h, x:x+w]


def retained(source, output):
    # Bright ink against dark backing in the annotated samples only.
    gray = cv2.cvtColor(source, cv2.COLOR_BGR2GRAY)
    ink = gray >= max(65, int(gray.max())*.70)
    if not ink.any():
        return None
    same = np.all(source == output, axis=2) & ink
    return float(same.sum()/ink.sum())


def legible(source, output, tol=24, share=.9):
    """v0.8.4 addition (old criteria unchanged): >= 90 % of the ink pixels within 24
    levels on every channel. A public text drawn from a neighbouring analysed frame or
    with a few changed edge pixels stays readable; an opaque or replaced patch does not."""
    gray = cv2.cvtColor(source, cv2.COLOR_BGR2GRAY)
    ink = gray >= max(65, int(gray.max())*.70)
    if not ink.any():
        return None
    close = np.all(cv2.absdiff(source, output) <= tol, axis=2) & ink
    return bool(close.sum() >= share*ink.sum())


class VisualAudit:
    def __init__(self, clip):
        self.clip = clip
        self.frames = {}
        self.examples = {}
        self.matched = set()
        self.instrumented = False
        self.wrong = 0

    def record(self, frame, state, placements):
        private, public = regions(self.clip, frame.frame_id)
        if placements:
            self.instrumented = True
            if any(tile.intersection(Rect(*r)).area >= .80*r[2]*r[3] for r in private for tile in placements):
                self.matched.add(hashlib.blake2b(frame.image, digest_size=16).digest())
            self.wrong += sum(any(tile.intersection(Rect(*r)).area >= .50*r[2]*r[3]
                                  for tile in placements) for r in public)
        boxes = private + public
        if boxes:
            self.frames[frame.frame_id] = (state, [crop(frame.image, r).copy() for r in boxes]
                                           if state not in ("blocked", "held") else [])

    def check(self, path):
        counts = Counter(matched_frames=len(self.matched), ui_alias=self.wrong)
        cap = cv2.VideoCapture(path)
        try:
            for i in range(max(self.frames, default=-1)+1):
                if not cap.grab():
                    raise ValueError("missing reference frame")
                if i not in self.frames:
                    continue
                state, patches = self.frames[i]
                private, public = regions(self.clip, i)
                counts["ui_all"] += len(public)
                counts["sensitive_frames"] += bool(private)
                if not patches:
                    continue
                ok, raw = cap.retrieve()
                if not ok:
                    raise ValueError("decode failure")
                frame = cv2.resize(raw, (1920, 1080), interpolation=cv2.INTER_AREA)
                worst = 0
                counts["fresh_sensitive_frames"] += bool(private)
                for j, (r, patch) in enumerate(zip(private+public, patches, strict=True)):
                    fraction = retained(crop(frame, r), patch)
                    kind = "private" if j < len(private) else "ui"
                    counts[kind] += 1
                    if fraction is None:
                        counts["unscored"] += 1
                        continue
                    if kind == "ui":
                        counts["preserved" if fraction == 1 else "ui_damaged"] += 1
                        counts["ui_legible"] += bool(legible(crop(frame, r), patch))
                    elif legible(crop(frame, r), patch):
                        counts["private_legible"] += 1  # leak check, same tolerance
                    else:
                        level = 2 if fraction == 1 else int(fraction > 0)
                        worst = max(worst, level)
                        counts[("covered", "fragment", "intact")[level]] += 1
                        if level or (state == "replaced" and np.ptp(patch) > 40):
                            key = (level, r, patch.tobytes())
                            if len(self.examples) < 256:
                                self.examples.setdefault(key, (i, patch))
                counts["intact_frames"] += worst == 2
                counts["fragment_only_frames"] += worst == 1
        finally:
            cap.release()
        if not self.instrumented:
            counts.pop("matched_frames", None)
            counts.pop("ui_alias", None)
        return dict(counts)
