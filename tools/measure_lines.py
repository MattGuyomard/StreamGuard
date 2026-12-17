"""Recognize the same anonymous crops with different microbatch sizes."""
from measure_presence import RapidOcrBackend, PresenceDetector, samples
import sys
import time
import numpy as np


def main():
    backend = RapidOcrBackend(provider=sys.argv[1])
    detector = PresenceDetector(backend)
    for path in sys.argv[2:]:
        frames = samples(path)
        crops = []
        det = []
        for image, _ in frames:
            start = time.perf_counter()
            boxes = detector.detect(image, 1920)
            det.append((time.perf_counter()-start)*1000)
            crops.extend(image[b.to_slices()].copy() for b in sorted(boxes, key=lambda b: -b.h)[:6])
        print(backend.device, "det", np.round(np.percentile(det, [50,95]), 1), len(crops), flush=True)
        for size in (1, 3, 6):
            times, good = [], 0
            for i in range(0, len(crops), size):
                start = time.perf_counter()
                result = backend.recognize_lines(crops[i:i+size])
                times.append(1000*(time.perf_counter()-start))
                good += sum(score >= .9 for _, score in result)
            print(size, np.round(np.percentile(times, [50,95]), 1), round(sum(times)/len(crops), 2),
                  "high confidence", good, flush=True)


if __name__ == "__main__":
    main()
