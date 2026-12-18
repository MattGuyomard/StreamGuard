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

    def __init__(self, min_confidence: float = 0.5, max_side_len: int = 4096, use_gpu: bool = False,
                 provider: str | None = None):
        self.min_confidence = min_confidence
        self.max_side_len = max_side_len
        self.use_gpu = use_gpu
        self.device = "cpu"
        self.provider = provider
        self.sessions = {}
        self.calls = {"det": 0, "cls": 0, "rec": 0}
        self._engine = None
        self._lock = threading.Lock()

    def warmup(self) -> None:
        with self._lock:
            if self._engine is not None:
                return
            try:
                from rapidocr import RapidOCR

                params = {"Global.log_level": "error", "Global.max_side_len": self.max_side_len}
                from streamguard.system.backends import PROVIDERS
                provider = self.provider or ("DmlExecutionProvider" if self.use_gpu and self.gpu_available()
                                             else "CPUExecutionProvider")
                if provider != "CPUExecutionProvider":
                    key = PROVIDERS[provider]
                    if not key:
                        raise ValueError("unsupported provider")
                    if provider == "CUDAExecutionProvider":
                        import onnxruntime as ort
                        ort.preload_dlls()
                    params[key] = True
                self._engine = RapidOCR(params=params)
                # Lazy sessions for orientation and recognition need actual text.
                import cv2
                sample = np.zeros((96, 256, 3), np.uint8)
                cv2.putText(sample, "Sample123", (12, 65), 0, 1.1, (255, 255, 255), 2)
                self._engine(sample)
                sessions = {k: getattr(self._engine, "text_" + k).session.session.get_providers()
                            for k in ("det", "cls", "rec")}
                if any(not ps or ps[0] != provider for ps in sessions.values()):
                    raise RuntimeError("unexpected execution provider")
                self.sessions = sessions
                self.provider = provider
                self.device = {"CPUExecutionProvider": "cpu", "CUDAExecutionProvider": "cuda",
                               "DmlExecutionProvider": "directml"}[provider]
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

    def recognize_lines(self, crops: list[np.ndarray]) -> list[tuple[str, float]]:
        """Already located horizontal lines, orientation then recognition, no DB detection."""
        if not crops:
            return []
        self.warmup()
        try:
            from rapidocr.ch_ppocr_rec.typings import TextRecInput
            with self._lock, PROFILER.stage("ocr.lines"):
                results = []
                step = max(6, len(crops)) if len(crops) <= 24 else 6
                if step != 6:
                    # v0.8.4: one inference for a whole recognition batch (<= 24 lines).
                    self._engine.text_cls.cls_batch_num = step
                    self._engine.text_rec.rec_batch_num = step
                for i in range(0, len(crops), step):
                    batch = [np.ascontiguousarray(c) for c in crops[i:i+step]]
                    oriented = self._engine.text_cls(batch)
                    rec = self._engine.text_rec(TextRecInput(img=oriented.img_list))
                    self.calls["cls"] += 1
                    self.calls["rec"] += 1
                    results.extend(zip(rec.txts, map(float, rec.scores), strict=True))
                if len(results) != len(crops):
                    raise ValueError("incomplete OCR batch")
                return results
        except Exception as exc:
            raise OcrUnavailableError("line recognition failed") from exc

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
        self.calls["det"] += 1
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
        self.calls["det"] += 1
        el = getattr(res, "elapse_list", None)
        if el and len(el) == 3:
            for name, sec in zip(("ocr.det", "ocr.cls", "ocr.rec"), el):
                if sec and name != "ocr.det":
                    self.calls[name[4:]] += 1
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
