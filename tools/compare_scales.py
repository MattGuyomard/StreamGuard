"""Paired privacy proxy on manual labels. Offline comparisons only."""
import argparse
from measure_presence import cv2, np, PresenceDetector, RapidOcrBackend, Rect
from streamguard.ocr.presence import change_rois, stroke_proposals
from visual_truth import regions


def detect(det, im, prev, mode, tick, cache):
    if mode == "native" or (mode == "periodic" and tick % 3 == 0):
        return det.detect(im, 1920)
    if mode == "tiles":
        boxes = []
        for x in (0, 896):
            for y in (0, 472):
                boxes.extend(Rect(b.x+x, b.y+y, b.w, b.h)
                             for b in det.detect(im[y:y+608, x:x+1024], 1024))
        return boxes
    boxes = det.detect(im, 960)
    if mode == "multi":
        return boxes + det.detect(im, 1920)
    if mode == "adaptive":
        if len(boxes) < 12 or cv2.mean(cv2.absdiff(im, prev))[0] > 15:
            return boxes + det.detect(im, 1920)
    if mode == "dynamic":
        for r in change_rois(prev, im):
            boxes.extend(Rect(b.x+r.x, b.y+r.y, b.w, b.h)
                         for b in det.detect(im[r.to_slices()], 768))
    if mode == "periodic":
        boxes.extend(cache)
    if mode == "strokes":
        boxes.extend(stroke_proposals(im))
    return boxes


def main():
    import time
    p = argparse.ArgumentParser()
    p.add_argument("a")
    p.add_argument("b")
    args = p.parse_args()
    det = PresenceDetector(RapidOcrBackend(provider="CUDAExecutionProvider"))
    for clip, path, starts in [("A", args.a, [75, 96, 142, 204]), ("B", args.b, [0, 119, 239, 340])]:
        cap = cv2.VideoCapture(path)
        if not path.endswith({"A": "011940.mp4", "B": "181229.mp4"}[clip]):
            raise ValueError("wrong source")
        samples = []
        for start in starts:
            cap.set(1, max(start-1, 0))
            prev = None
            for i in range(max(start-1, 0), start+3):
                ok, im = cap.read()
                if not ok:
                    raise ValueError("decode failure")
                im = cv2.resize(im, (1920, 1080), interpolation=cv2.INTER_AREA)
                if i >= start:
                    samples.append((i, im, prev if prev is not None else im))
                prev = im
        cap.release()
        det.detect(samples[0][1], 1920)
        for mode in ("native", "960", "multi", "tiles", "adaptive", "dynamic", "strokes", "periodic"):
            times, hits, strict, ordinary, small, cache = [], [], [], [], [], []
            for tick, (i, im, prev) in enumerate(samples):
                t = time.perf_counter()
                boxes = detect(det, im, prev, mode, tick, cache)
                times.append(1000*(time.perf_counter()-t))
                if tick % 3 == 0:
                    cache = list(boxes)
                private, public = regions(clip, i)
                for j, r in enumerate(private+public):
                    rect = Rect(*r)
                    hit = any(b.pad(max(4, b.h//2)).intersection(rect).area == rect.area for b in boxes)
                    if j < len(private):
                        hits.append(hit)
                        strict.append(any(b.intersection(rect).area >= .7*rect.area and b.area <= 6*rect.area for b in boxes))
                        if rect.h <= 14:
                            small.append(hit)
                    else:
                        ordinary.append(hit)
            print(clip, mode, np.round(np.percentile(times, [50,95]), 1), "match", sum(strict),
                  "full", sum(hits), len(hits), "small", sum(small), len(small),
                  "ui", sum(ordinary), len(ordinary), flush=True)


if __name__ == "__main__":
    main()
