"""Local tensor and accuracy probe. No images or recognised strings are logged."""
import sys
import time
from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from streamguard.ocr.rapidocr_backend import RapidOcrBackend


def main():
    shapes = []
    original = ort.InferenceSession.run

    def trace(self, outputs, inputs, *args, **kwargs):
        shapes.append(next(iter(inputs.values())).shape)
        return original(self, outputs, inputs, *args, **kwargs)

    backend = RapidOcrBackend(use_gpu=True)
    backend.warmup()
    engine = backend._engine
    ort.InferenceSession.run = trace
    try:
        for limit in (736, 384, 192):
            engine.text_det.limit_side_len = limit
            for w, h in ((320, 160), (640, 360), (1920, 1080)):
                times, hits = [], 0
                for i in range(7):
                    image = np.full((h, w, 3), 38, np.uint8)
                    label = f"User{123+i}"
                    cv2.putText(image, label, (20, 72), 0, (0.45, .7, 1)[i % 3],
                                (248, 248, 248), 1, cv2.LINE_AA)
                    shapes.clear()
                    start = time.perf_counter()
                    res = backend.detect(image)
                    if i:
                        times.append((time.perf_counter()-start)*1000)
                        hits += any(r.text == label for r in res.lines)
                print(limit, w, shapes, hits, round(np.median(times), 1), flush=True)
        # Compare known line boxes, independently of page layout/detection.
        for mode in ("full", "adaptive", "single", "batch"):
            durations, hits = [], 0
            for j in range(4):
                crops = []
                for i in range(6):
                    crop = np.full((54, 260, 3), 42, np.uint8)
                    cv2.putText(crop, f"Player{123+i}", (6, 38), 0, (.5, .85, 1.3)[i % 3],
                                (255, 255, 255), 2, cv2.LINE_AA)
                    crops.append(crop)
                shapes.clear()
                start = time.perf_counter()
                if mode == "batch":
                    reads = [t for t, _ in backend.recognize_lines(crops)]
                elif mode == "single":
                    reads = [backend.recognize_lines([c])[0][0] for c in crops]
                else:
                    reads = []
                    for crop in crops:
                        # Synthetic contrast-based ink height proxy, experimental only.
                        height = np.count_nonzero((crop[..., 0] > 128).any(axis=1))
                        engine.text_det.limit_side_len = 736 if mode == "full" else min(
                            736, max(96, round(54 * 48 / max(1, height))))
                        reads.append("".join(w.text for w in backend.detect(crop).lines))
                if j:
                    durations.append((time.perf_counter()-start)*1000)
                    hits += sum(t == f"Player{123+i}" for i, t in enumerate(reads))
            print(mode, "ms/6", round(np.median(durations), 1), "exact/18", hits, "runs/6", len(shapes))
    finally:
        ort.InferenceSession.run = original


if __name__ == "__main__":
    main()
