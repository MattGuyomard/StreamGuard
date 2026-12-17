"""RapidOCR backend (PP-OCR ONNX models, executed locally by ONNX Runtime).

The default models ship inside the ``rapidocr`` wheel (Apache-2.0), so no network access
is needed at runtime. Word-level boxes come from RapidOCR's CTC alignment
(``return_word_box``) and are approximate for very small or stylised text.
"""

from __future__ import annotations

import logging
import threading
import time

import numpy as np

from streamguard.core.errors import OcrUnavailableError
from streamguard.core.geometry import Rect
from streamguard.core.profiling import PROFILER
from streamguard.core.types import OcrResult, RegionLevel, RegionSource, TextRegion, new_region_id
from streamguard.ocr.base import OcrBackend

log = logging.getLogger(__name__)


def _poly(box) -> tuple[tuple[float, float], ...]:
    return tuple((float(p[0]), float(p[1])) for p in box)


class RapidOcrBackend(OcrBackend):
    name = "rapidocr"

    def __init__(self, min_confidence: float = 0.5, max_side_len: int = 4096, use_gpu: bool = False):
        self.min_confidence = min_confidence
        self.max_side_len = max_side_len
        self.use_gpu = use_gpu
        self.device = "cpu"
        self._engine = None
        self._lock = threading.Lock()

    def warmup(self) -> None:
        with self._lock:
            if self._engine is not None:
                return
            try:
                from rapidocr import RapidOCR

                params = {"Global.log_level": "error", "Global.max_side_len": self.max_side_len}
                if self.use_gpu and self.gpu_available():
                    # DirectML (any DX12 GPU, Windows). Needs the onnxruntime-directml wheel;
                    # without it the CPU provider is used (same results, measured).
                    params["EngineConfig.onnxruntime.use_dml"] = True
                    self.device = "directml"
                self._engine = RapidOCR(params=params)
                self._engine(np.full((32, 64, 3), 255, np.uint8))
            except Exception as exc:  # noqa: BLE001 - any backend failure means "unavailable"
                self._engine = None
                raise OcrUnavailableError(f"RapidOCR could not start: {exc.__class__.__name__}") from exc

    @staticmethod
    def gpu_available() -> bool:
        try:
            import onnxruntime as ort

            return "DmlExecutionProvider" in ort.get_available_providers()
        except Exception:  # noqa: BLE001
            return False

    def detect_boxes(self, image_bgr: np.ndarray) -> list[Rect]:
        """Text presence only (detection model, no recognition): axis-aligned line boxes."""
        if image_bgr is None or image_bgr.ndim != 3 or image_bgr.shape[2] != 3:
            raise ValueError("expected a BGR uint8 image")
        self.warmup()
        t0 = time.perf_counter()
        try:
            with self._lock:
                res = self._engine(np.ascontiguousarray(image_bgr), use_det=True, use_cls=False, use_rec=False)
        except Exception as exc:  # noqa: BLE001
            raise OcrUnavailableError(f"RapidOCR failed: {exc.__class__.__name__}") from exc
        PROFILER.add("ocr.det_only", (time.perf_counter() - t0) * 1000)
        boxes = getattr(res, "boxes", None)
        if boxes is None:
            return []
        return [Rect.from_points(_poly(b)) for b in boxes]

    def detect(self, image_bgr: np.ndarray) -> OcrResult:
        if image_bgr is None or image_bgr.ndim != 3 or image_bgr.shape[2] != 3:
            raise ValueError("expected a BGR uint8 image")
        self.warmup()
        h, w = image_bgr.shape[:2]
        t0 = time.perf_counter()
        try:
            with self._lock:
                res = self._engine(np.ascontiguousarray(image_bgr), use_det=True, use_cls=True, use_rec=True,
                                   return_word_box=True)  # explicit: RapidOCR keeps the last flags
        except Exception as exc:  # noqa: BLE001
            raise OcrUnavailableError(f"RapidOCR failed: {exc.__class__.__name__}") from exc
        el = getattr(res, "elapse_list", None)
        if el and len(el) == 3:
            for name, sec in zip(("ocr.det", "ocr.cls", "ocr.rec"), el):
                PROFILER.add(name, (sec or 0.0) * 1000)
        PROFILER.add("ocr.call", (time.perf_counter() - t0) * 1000)
        out = OcrResult(self.name, (w, h))
        boxes = getattr(res, "boxes", None)
        if boxes is None or len(boxes) == 0:
            out.elapsed_ms = (time.perf_counter() - t0) * 1000
            return out
        txts = list(res.txts or ())
        scores = list(res.scores or ())
        words_per_line = list(getattr(res, "word_results", None) or ())
        for i, box in enumerate(boxes):
            score = float(scores[i]) if i < len(scores) else 0.0
            if score < self.min_confidence:
                out.weak.append(Rect.from_points(_poly(box)))
                continue
            line = TextRegion(new_region_id("l"), _poly(box), txts[i], score, RegionSource.OCR, RegionLevel.LINE)
            out.lines.append(line)
            words = words_per_line[i] if i < len(words_per_line) else ()
            added = 0
            for wtxt, wscore, wbox in words or ():
                if not wtxt or not str(wtxt).strip() or wbox is None:
                    continue
                out.words.append(TextRegion(new_region_id("w"), _poly(wbox), str(wtxt), float(wscore),
                                            RegionSource.OCR, RegionLevel.WORD, line_id=line.id))
                added += 1
            if added == 0:  # no word split available: the line is the selectable unit
                out.words.append(TextRegion(new_region_id("w"), line.polygon, line.text, score,
                                            RegionSource.OCR, RegionLevel.WORD, line_id=line.id))
        out.elapsed_ms = (time.perf_counter() - t0) * 1000
        return out
