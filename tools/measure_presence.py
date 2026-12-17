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


def scene(i, kind):
    """Independent racing overlay or moving arena labels, text height from actual ink."""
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
