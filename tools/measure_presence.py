"""Local detection benchmark. Ground truth in generated scenes only."""
import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from streamguard.core.geometry import Rect
from streamguard.ocr.rapidocr_backend import RapidOcrBackend
from streamguard.ocr.presence import PresenceDetector, local_proposals, stroke_proposals


_TEXTURE = None
PANEL_PUBLIC = ("Map", "Party", "Craft", "Emotes", "Store")
PANEL_HINT = "Reach the tower before sunset"


def _ink_rect(img, text, org, scale, thick, colour):
    # Local ROI only (the sequence must be generated faster than real time).
    x0, y0 = max(0, org[0] - 8), max(0, org[1] - 48)
    roi = img[y0:org[1] + 16, x0:org[0] + 640]
    ink = np.zeros(roi.shape[:2], np.uint8)
    cv2.putText(ink, text, (org[0] - x0, org[1] - y0), 0, scale, 255, thick, cv2.LINE_AA)
    x, y, w, h = cv2.boundingRect((ink > 90).astype(np.uint8))
    a = ink[..., None].astype(np.float32) / 255.
    roi[:] = (np.asarray(colour, np.float32) * a + roi * (1 - a)).astype(np.uint8)
    return Rect(x0 + x, y0 + y, w, h)


_PANEL_CACHE = {}


def panel_scene(i):
    """Cached: the replay source and the audit both need frame ``i``."""
    if i not in _PANEL_CACHE:
        if len(_PANEL_CACHE) > 96:
            _PANEL_CACHE.pop(next(iter(_PANEL_CACHE)))
        img, private, public = _panel_scene(i)
        img.setflags(write=False)
        _PANEL_CACHE[i] = img, private, public
    img, private, public = _PANEL_CACHE[i]
    return img.copy(), private, public


def _panel_scene(i):
    """v0.8.4 independent sequence (not derived from the development clips): a dense,
    contrasted texture panning 6 px per frame, a static toolbar of five labels and a
    static hint (public), two moving name tags (one plain-word name), and a name that
    flashes for two frames. Returns (image, private_rects, public_rects)."""
    global _TEXTURE
    if _TEXTURE is None:
        rng = np.random.default_rng(84)
        t = rng.integers(0, 256, (1200, 3400, 3), dtype=np.uint8)
        _TEXTURE = cv2.GaussianBlur(t, (0, 0), 1.6)
    x0 = (6 * i) % 1400
    img = np.ascontiguousarray(_TEXTURE[60:1140, x0:x0 + 1920])
    private, public = [], []
    # Static HUD: darker bar with labels, a hint line at the top.
    cv2.rectangle(img, (520, 1010), (1400, 1070), (30, 30, 30), cv2.FILLED)
    for j, word in enumerate(PANEL_PUBLIC):
        public.append(_ink_rect(img, word, (560 + 170*j, 1050), .8, 2, (235, 235, 235)))
    cv2.rectangle(img, (700, 40), (1220, 90), (25, 25, 25), cv2.FILLED)
    public.append(_ink_rect(img, PANEL_HINT, (720, 74), .8, 2, (240, 230, 200)))
    # Moving name tags over the texture.
    for j, name in enumerate(("@Nova31", "Kestrel")):
        x = 300 + 500*j + int(160*np.sin(.11*i + j))
        y = 420 + 160*j + (3*i) % 90
        cv2.rectangle(img, (x-6, y-30), (x+170, y+10), (20, 20, 20), cv2.FILLED)
        private.append(_ink_rect(img, name, (x, y), .9, 2, (255, 255, 255)))
    if i % 23 in (11, 12):
        private.append(_ink_rect(img, "Rowan77", (1500, 640), .9, 2, (255, 255, 255)))
    return img, private, public


def scene(i, kind):
    """Independent racing overlay or moving arena labels, text height from actual ink."""
    if kind == "panel":
        img, private, _ = panel_scene(i)
        return img, private
    img = np.empty((1080, 1920, 3), np.uint8)
    cv2.rectangle(img, (0, 0), (1919, 1079), (55, 40, 35), cv2.FILLED)
    cv2.line(img, (900, 400), (500 + (i*19) % 400, 1080), (180, 130, 100), 12)
    cv2.circle(img, (420 + (i*11) % 920, 590), 75, (80, 145, 210), -1)
    labels = []
    for j in range(6):
        x, y = ((110, 110 + 48*j) if kind == "race" else
                (210 + 530*(j % 3) + int(90*np.sin(.15*i+j)), 430 + 420*(j//3) + i%37))
        if j == 5 and i % 4:
            continue
        label = f"@Nova{30+j}"
        scale = (.32, .39, .46, .6, .75, .9)[j]
        roi = img[y:y+48, x:x+240]
        ink = np.zeros(roi.shape[:2], np.uint8)
        cv2.putText(ink, label, (3, 32), 0, scale, 255, 1 if scale < .5 else 2, cv2.LINE_AA)
        roi[:] = cv2.add(roi, cv2.cvtColor(ink, cv2.COLOR_GRAY2BGR))
        left, top, w, h = cv2.boundingRect((ink > 90).astype(np.uint8))
        labels.append(Rect(x+left, y+top, w, h))
    cv2.putText(img, "Score 800", (1420, 112), 0, 1.0, (255, 255, 255), 2)
    return img, labels


def samples(path):
    if not path:
        return [scene(i, k) for k in ("race", "arena") for i in range(5)]
    cap = cv2.VideoCapture(path)
    try:
        frames = []
        for i in np.linspace(0, max(0, int(cap.get(cv2.CAP_PROP_FRAME_COUNT))-1), 10, dtype=int):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
            ok, im = cap.read()
            if not ok:
                raise ValueError("unreadable video")
            frames.append((cv2.resize(im, (1920, 1080), interpolation=cv2.INTER_AREA), []))
        return frames
    finally:
        cap.release()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video")
    parser.add_argument("--compare-inputs", action="store_true")
    parser.add_argument("--strokes", action="store_true", help="check padded coverage on 240 annotated frames")
    args = parser.parse_args()
    if args.strokes:
        for kind in ("race", "arena"):
            times, hits, small = [], [], []
            for i in range(120):
                im, labels = scene(i, kind)
                t = time.perf_counter()
                proposals = stroke_proposals(im)
                times.append(1000*(time.perf_counter()-t))
                for r in labels:
                    hit = any(b.pad(max(4, b.h//2)).intersection(r).area == r.area for b in proposals)
                    hits.append(hit)
                    if r.h <= 14:
                        small.append(hit)
            print(kind, "padded coverage", sum(hits), len(hits), "small", sum(small), len(small),
                  "ms", np.round(np.percentile(times, [50, 95, 99]), 2))
        return
    ocr = RapidOcrBackend(use_gpu=True)
    detector = PresenceDetector(ocr)
    session = detector.model.session.session
    run = session.run
    shapes = set()

    def traced(outputs, inputs, *a, **kw):
        shapes.add(next(iter(inputs.values())).shape)
        return run(outputs, inputs, *a, **kw)
    session.run = traced
    for path in ([None, args.video] if args.video else [None]):
        frames = samples(path)
        if args.compare_inputs:
            timings = []
            for image, _ in frames:
                data = cv2.resize(image, (1920, 1088))
                start = time.perf_counter()
                expected = detector.model.get_preprocess()(data)
                split = time.perf_counter()
                actual = detector.tensor(data)
                end = time.perf_counter()
                if not np.array_equal(expected, actual):
                    raise AssertionError("detector input mismatch")
                timings.append(((split-start)*1000, (end-split)*1000))
            print("equal tensors", len(timings), "median ms", np.median(timings, axis=0))
        # Native detector agreement is a proxy, never labelled as real recall.
        if path:
            frames = [(im, detector.detect(im, 1920)) for im, _ in frames]
        print(ocr.provider, "native agreement" if path else "annotated recall")
        for mode, width in [("single", w) for w in (640, 960, 1280, 1600, 1920)] + [
                ("multi", 960), ("dynamic", 960), ("edges", 0), ("hybrid", 960)]:
            times, hits, small, counts = [], [], [], []
            shapes.clear()
            for i, (im, truth) in enumerate(frames):
                t = time.perf_counter()
                boxes = local_proposals(im) if not width else detector.scan(im, width, mode, frames[i-1][0])
                times.append(1000*(time.perf_counter()-t))
                counts.append(len(boxes))
                for r in truth:
                    match = any(r.intersection(b).area >= .70*r.area and b.area <= 6*r.area for b in boxes)
                    hits.append(match)
                    if r.h <= 14:
                        small.append(match)
            print(mode, width, sorted(shapes), np.round(np.percentile(times, [50,95,99]), 1),
                  "boxes", np.mean(counts), "hits", sum(hits), len(hits), "small", sum(small), len(small), flush=True)


if __name__ == "__main__":
    main()
