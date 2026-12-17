"""Static image pipeline: OCR analysis, then protection of the selected regions.

``protect`` never returns the untouched original as a protected result:
* a region that fails, or whose replacement still reads as the original, becomes opaque;
* if a region cannot be located or the frame itself is invalid, the whole output is a
  neutral slate (scope unknown -> block everything).
"""

from __future__ import annotations

import difflib
import logging
import time
from dataclasses import dataclass, field, replace

import numpy as np

from streamguard.core.profiling import PROFILER
from streamguard.anonymize.aliases import AliasManager, ReplacementMode, normalize_name
from streamguard.classification.layout import scoreboard_names
from streamguard.classification.rules import Category, Classification, RuleBasedClassifier
from streamguard.config import AppConfig
from streamguard.core.errors import OcrUnavailableError
from streamguard.core.geometry import Rect
from streamguard.core.types import OcrResult, TextRegion
from streamguard.ocr.base import OcrBackend
from streamguard.privacy.failsafe import OPAQUE_BGR, OutputState, RegionStatus, safe_slate
from streamguard.reconstruction.inpaint import Reconstructor, build_removal_mask, mask_bbox, opaque_fill
from streamguard.render.text_renderer import TextRenderer
from streamguard.style.analyzer import StyleAnalyzer
from streamguard.style.fonts import FontLibrary, FontMatch

log = logging.getLogger(__name__)


def _compact(s: str) -> str:
    return "".join(ch for ch in normalize_name(s) if ch.isalnum())


def text_matches(candidate: str | None, original: str | None, threshold: float = 0.75) -> bool:
    """Is ``candidate`` (OCR output) a readable rendition of ``original``?"""
    if not candidate or not original:
        return False
    a, b = _compact(candidate), _compact(original)
    if len(b) < 2 or not a:
        return False
    if b in a:
        return True
    if len(a) < 2:
        return False
    # Compare against each window of a with the original length (OCR may merge words).
    best = difflib.SequenceMatcher(None, a, b).ratio()
    if len(a) > len(b):
        for i in range(0, len(a) - len(b) + 1):
            best = max(best, difflib.SequenceMatcher(None, a[i : i + len(b)], b).ratio())
    return best >= threshold


@dataclass(slots=True)
class RegionRequest:
    region: TextRegion
    mode: ReplacementMode
    custom_text: str | None = None
    font_hint: FontMatch | None = None  # cached font (video tracks); skips the font search
    keep_font_size: bool = False  # use the hint's size as is (shared column style)
    bounds: Rect | None = None  # hard limit for the replacement (never drawn over neighbours)


@dataclass(slots=True)
class RegionReport:
    region_id: str
    status: RegionStatus
    mode: str
    method: str = ""
    reason: str = ""
    verification: str = "not_run"  # passed | leak_detected | unavailable | skipped_no_text | disabled
    style: dict = field(default_factory=dict)
    render: dict = field(default_factory=dict)
    timings_ms: dict = field(default_factory=dict)
    font_match: FontMatch | None = None  # for caching by callers; not part of diagnostics
    zone: Rect | None = None  # pixels this region may have changed (image coordinates)


@dataclass(slots=True)
class AnalysisResult:
    ocr: OcrResult
    classifications: dict[str, Classification]
    timings_ms: dict


@dataclass(slots=True)
class ProtectionResult:
    image: np.ndarray
    state: OutputState
    reports: list[RegionReport]
    modified_mask: np.ndarray  # bool, pixels the pipeline was allowed to change
    timings_ms: dict
    errors: list[str] = field(default_factory=list)


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 2)


class StaticImagePipeline:
    def __init__(self, config: AppConfig | None = None, ocr: OcrBackend | None = None,
                 fonts: FontLibrary | None = None, aliases: AliasManager | None = None):
        self.config = config or AppConfig()
        if ocr is None:
            from streamguard.ocr.rapidocr_backend import RapidOcrBackend

            ocr = RapidOcrBackend(self.config.ocr.min_confidence, self.config.ocr.max_side_len, self.config.ocr.use_gpu,
                                  provider=self.config.ocr.provider)
        self.ocr = ocr
        rc = self.config.render
        self.fonts = fonts or FontLibrary.discover(rc.font_dirs, rc.use_system_fonts)
        pc = self.config.protection
        self.aliases = aliases or AliasManager(pc.placeholder_text, pc.numbered_prefix, pc.anonymous_text)
        self.classifier = RuleBasedClassifier(pc.known_names)
        self.analyzer = StyleAnalyzer(self.fonts, match_fonts=rc.match_fonts)
        self.reconstructor = Reconstructor()
        self.renderer = TextRenderer(self.fonts)

    # ------------------------------------------------------------------ analysis
    def analyze(self, image_bgr: np.ndarray) -> AnalysisResult:
        t0 = time.perf_counter()
        ocr = self.ocr.detect(image_bgr)
        t1 = time.perf_counter()
        cls = {r.id: self.classifier.classify(r) for r in ocr.words + ocr.lines}
        for wid in scoreboard_names(ocr.words):
            if cls[wid].category is not Category.PLAYER_NAME or cls[wid].score < 0.92:
                cls[wid] = Classification(Category.PLAYER_NAME, 0.92, ["scoreboard name column (layout)"])
        return AnalysisResult(ocr, cls, {"ocr": round(ocr.elapsed_ms, 2), "classification": _ms(t1),
                                         "total": _ms(t0)})

    # ------------------------------------------------------------------ protection
    def protect(self, image_bgr: np.ndarray, requests: list[RegionRequest],
                known_regions: list[TextRegion] | None = None, verify: bool | None = None) -> ProtectionResult:
        """Protect ``requests``. ``known_regions`` (all OCR detections) are never used as
        texture sources during reconstruction, so no other text can be cloned around.
        ``verify`` overrides ``config.protection.verify_with_ocr`` (video: keyframes only)."""
        t0 = time.perf_counter()
        try:
            if image_bgr is None or image_bgr.ndim != 3 or image_bgr.shape[2] != 3 or image_bgr.dtype != np.uint8:
                raise ValueError("invalid frame")
            H, W = image_bgr.shape[:2]
            if not requests:
                return ProtectionResult(image_bgr.copy(), OutputState.UNPROTECTED_BY_USER, [],
                                        np.zeros((H, W), bool), {"total": _ms(t0)})
            with PROFILER.stage("copy.frame"):
                out = image_bgr.copy()
            allowed = np.zeros((H, W), bool)
            forbidden = np.zeros((H, W), bool)
            for r in [q.region for q in requests] + list(known_regions or []):
                fr = r.rect.pad(max(2, r.rect.h // 3)).clip(W, H)
                forbidden[fr.to_slices()] = True
            reports: list[RegionReport] = []
            do_verify = self.config.protection.verify_with_ocr if verify is None else verify
            for req in requests:
                if req.region.rect.clip(W, H).is_empty:
                    raise ValueError("a selected region lies outside the frame")
                # Verification is batched below: one OCR pass per group of nearby zones.
                # Private workspace with a halo for neighbouring texture samples.
                r = req.region.rect
                win = r.pad(max(32, 5 * r.h)).clip(W, H)
                sl = win.to_slices()
                region = replace(req.region, polygon=tuple((x-win.x, y-win.y) for x, y in req.region.polygon))
                bounds = None if req.bounds is None else replace(req.bounds, x=req.bounds.x-win.x,
                                                                  y=req.bounds.y-win.y)
                local = replace(req, region=region, bounds=bounds)
                patch, rep, z = self._protect_region(image_bgr[sl], out[sl], local, forbidden[sl], False)
                zone = replace(z, x=z.x+win.x, y=z.y+win.y)
                out[zone.to_slices()] = patch[z.to_slices()]
                rep.zone = zone
                allowed[zone.to_slices()] = True
                reports.append(rep)
            if do_verify:
                out = self._verify_batch(out, requests, reports)
            degraded = any(r.status is RegionStatus.OPAQUE_FALLBACK for r in reports)
            state = OutputState.DEGRADED if degraded else OutputState.PROTECTED
            return ProtectionResult(out, state, reports, allowed, {"total": _ms(t0)})
        except Exception as exc:  # noqa: BLE001 - scope unknown: block the whole frame
            log.error("protection failed, output blocked: %s", exc.__class__.__name__)
            h, w = (image_bgr.shape[:2] if isinstance(image_bgr, np.ndarray) and image_bgr.ndim >= 2
                    else (360, 640))
            return ProtectionResult(safe_slate((w, h)), OutputState.BLOCKED, [], np.ones((h, w), bool),
                                    {"total": _ms(t0)}, [f"{exc.__class__.__name__}: protection blocked"])

    def _protect_region(self, original: np.ndarray, out: np.ndarray, req: RegionRequest,
                        forbidden: np.ndarray | None = None, verify: bool | None = None):
        H, W = original.shape[:2]
        region = req.region
        rep = RegionReport(region.id, RegionStatus.REPLACED, req.mode.value)
        # Known zone used if anything below fails.
        fallback_zone = region.rect.pad(max(2, region.rect.h // 6)).clip(W, H)
        try:
            t = time.perf_counter()
            analysis = self.analyzer.analyze(original, region, req.font_hint, req.keep_font_size)
            rep.style = analysis.style.summary()
            rep.font_match = analysis.style.font
            rep.timings_ms["style"] = _ms(t)
            PROFILER.add("render.style", rep.timings_ms["style"])

            t = time.perf_counter()
            mask = build_removal_mask(original.shape, analysis, self.config.protection.mask_padding_ratio)
            limit = mask_bbox(mask)
            zone = limit.union(fallback_zone)
            rep.timings_ms["mask"] = _ms(t)
            PROFILER.add("render.mask", rep.timings_ms["mask"])

            if req.mode is ReplacementMode.MASK:
                rep.status, rep.method, rep.verification = RegionStatus.MASKED, "opaque", "disabled"
                return opaque_fill(out, zone, OPAQUE_BGR), rep, zone

            t = time.perf_counter()
            rec = self.reconstructor.remove(out, mask, analysis, forbidden)
            rep.method = rec.method
            rep.timings_ms["reconstruction"] = _ms(t)
            PROFILER.add("render.background", rep.timings_ms["reconstruction"])
            if not rec.quality_ok:
                return self._fallback(out, zone, rep, f"residual text pixels {rec.residual_ratio:.3f}")

            alias = self.aliases.alias_for(region.text, req.mode, req.custom_text)
            t = time.perf_counter()
            if req.bounds is not None:
                limit = limit.intersection(req.bounds)
                if limit.is_empty:
                    raise ValueError("no room for the replacement")
            rendered, info = self.renderer.render(rec.image, alias or "", analysis, limit)
            rep.render = {"fitted": info.fitted, "scale": round(info.scale, 3), "font_size": info.font_size,
                          "font": info.font_name, "condense": round(info.condense, 3)}
            rep.timings_ms["render"] = _ms(t)
            PROFILER.add("render.text", rep.timings_ms["render"])

            t = time.perf_counter()
            rep.verification = self._verify(rendered, zone, region.text, verify)
            rep.timings_ms["verification"] = _ms(t)
            if rep.verification == "leak_detected":
                return self._fallback(rendered, zone, rep, "original text still readable after replacement")
            return rendered, rep, zone
        except Exception as exc:  # noqa: BLE001 - the zone is known: hide it
            return self._fallback(out, fallback_zone, rep, f"{exc.__class__.__name__} during replacement")

    def _fallback(self, image: np.ndarray, zone: Rect, rep: RegionReport, reason: str):
        rep.status = RegionStatus.OPAQUE_FALLBACK
        rep.reason = reason
        log.warning("region %s: opaque fallback (%s)", rep.region_id, reason.split(" ")[0])
        image[zone.to_slices()] = OPAQUE_BGR
        return image, rep, zone

    def _verify_batch(self, image: np.ndarray, requests: list[RegionRequest],
                      reports: list[RegionReport]) -> np.ndarray:
        """Re-read the replaced zones and hide any whose original text is still readable.
        Nearby zones are read together (one OCR call per cluster instead of one per region:
        the OCR dominates the cost of a keyframe)."""
        H, W = image.shape[:2]
        todo = [(q, r) for q, r in zip(requests, reports)
                if r.status is RegionStatus.REPLACED and r.zone is not None]
        for q, r in zip(requests, reports):
            if r.status is RegionStatus.REPLACED and not q.region.text:
                r.verification = "skipped_no_text"
        todo = [(q, r) for q, r in todo if q.region.text]
        clusters: list[tuple[Rect, list]] = []
        for q, r in todo:
            win = r.zone.pad(max(8, r.zone.h // 2)).clip(W, H)
            for i, (c, members) in enumerate(clusters):
                if not c.intersection(win.pad(r.zone.h)).is_empty:
                    clusters[i] = (c.union(win), members + [(q, r)])
                    break
            else:
                clusters.append((win, [(q, r)]))
        out = image
        for win, members in clusters:
            # Very large unions read worse (OCR downscaling): split them back.
            groups = [members] if win.area <= 0.25 * W * H else [[m] for m in members]
            for g in groups:
                w = win if len(groups) == 1 else g[0][1].zone.pad(max(8, g[0][1].zone.h // 2)).clip(W, H)
                try:
                    with PROFILER.stage("verify.ocr"):
                        res = self.ocr.detect(np.ascontiguousarray(out[w.to_slices()]))
                except OcrUnavailableError:
                    for _, r in g:
                        r.verification = "unavailable"
                        out, _, _ = self._fallback(out, r.zone, r, "verification unavailable")
                    continue
                texts = [x.text for x in res.words + res.lines]
                for q, r in g:
                    if any(text_matches(t, q.region.text) for t in texts):
                        r.verification = "leak_detected"
                        out, _, _ = self._fallback(out, r.zone, r, "original text still readable after replacement")
                    else:
                        r.verification = "passed"
        return out

    def _verify(self, image: np.ndarray, zone: Rect, original_text: str | None,
                verify: bool | None = None) -> str:
        if not (self.config.protection.verify_with_ocr if verify is None else verify):
            return "disabled"
        if not original_text:
            return "skipped_no_text"
        H, W = image.shape[:2]
        win = zone.pad(max(8, zone.h // 2)).clip(W, H)
        crop = np.ascontiguousarray(image[win.to_slices()])
        try:
            res = self.ocr.detect(crop)
        except OcrUnavailableError:
            return "unavailable"
        for r in res.words + res.lines:
            if text_matches(r.text, original_text):
                return "leak_detected"
        return "passed"
