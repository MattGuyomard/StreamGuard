"""End-to-end tests of the static engine with the real local OCR backend."""

import numpy as np
import pytest

from streamguard.anonymize.aliases import ReplacementMode
from streamguard.config import AppConfig
from streamguard.core.errors import OcrUnavailableError
from streamguard.core.geometry import Rect
from streamguard.core.types import TextRegion
from streamguard.ocr.base import OcrBackend
from streamguard.pipeline.static_pipeline import RegionRequest, StaticImagePipeline, text_matches
from streamguard.privacy.failsafe import OutputState, RegionStatus
from streamguard.testing.synthetic import BACKGROUNDS, generate_sample

pytestmark = pytest.mark.ocr


def _pipeline(ocr_backend, font_library, **prot):
    cfg = AppConfig()
    for k, v in prot.items():
        setattr(cfg.protection, k, v)
    return StaticImagePipeline(cfg, ocr=ocr_backend, fonts=font_library)


def _find(words, name):
    return [w for w in words if text_matches(w.text, name)]


@pytest.mark.parametrize("seed", range(8))
def test_names_are_detected_replaced_and_not_readable(ocr_backend, font_library, seed):
    sample = generate_sample(seed, font_library, background=BACKGROUNDS[seed % 4])
    pipe = _pipeline(ocr_backend, font_library)
    analysis = pipe.analyze(sample.image_bgr)
    requests = []
    for gt in sample.texts:
        found = _find(analysis.ocr.words, gt.text)
        assert found, f"OCR missed a synthetic name on {sample.background}"
        requests.append(RegionRequest(found[0], ReplacementMode.NUMBERED))
    result = pipe.protect(sample.image_bgr, requests)
    assert result.state in (OutputState.PROTECTED, OutputState.DEGRADED)
    assert all(r.status in (RegionStatus.REPLACED, RegionStatus.OPAQUE_FALLBACK) for r in result.reports)

    # Privacy: the original names are no longer readable by the OCR anywhere in the output.
    after = ocr_backend.detect(result.image)
    for gt in sample.texts:
        assert not any(text_matches(w.text, gt.text) for w in after.words + after.lines)

    # Preservation: every pixel outside the declared modified zones is untouched.
    changed = np.any(result.image != sample.image_bgr, axis=2)
    assert not np.any(changed & ~result.modified_mask)


def test_replacement_text_is_rendered_and_readable(ocr_backend, font_library):
    sample = generate_sample(0, font_library, background="solid")
    pipe = _pipeline(ocr_backend, font_library)
    analysis = pipe.analyze(sample.image_bgr)
    gt = sample.texts[0]
    region = _find(analysis.ocr.words, gt.text)[0]
    result = pipe.protect(sample.image_bgr, [RegionRequest(region, ReplacementMode.CUSTOM, "Streamer")])
    assert result.reports[0].status is RegionStatus.REPLACED
    after = ocr_backend.detect(result.image)
    assert any("streamer" in (w.text or "").lower() for w in after.words)


def test_mask_mode_is_opaque(ocr_backend, font_library):
    sample = generate_sample(1, font_library, background="texture")
    pipe = _pipeline(ocr_backend, font_library)
    region = _find(pipe.analyze(sample.image_bgr).ocr.words, sample.texts[0].text)[0]
    result = pipe.protect(sample.image_bgr, [RegionRequest(region, ReplacementMode.MASK)])
    assert result.reports[0].status is RegionStatus.MASKED
    r = region.rect
    patch = result.image[r.y + 1 : r.y2 - 1, r.x + 1 : r.x2 - 1]
    assert patch.reshape(-1, 3).std(axis=0).max() == 0


def test_leaking_render_falls_back_to_opaque(ocr_backend, font_library, monkeypatch):
    """Failure injection: a renderer that writes the ORIGINAL text must be caught."""
    sample = generate_sample(2, font_library, background="solid")
    pipe = _pipeline(ocr_backend, font_library)
    region = _find(pipe.analyze(sample.image_bgr).ocr.words, sample.texts[0].text)[0]
    real_render = pipe.renderer.render
    monkeypatch.setattr(pipe.renderer, "render",
                        lambda base, text, analysis, max_rect: real_render(base, region.text, analysis, max_rect))
    result = pipe.protect(sample.image_bgr, [RegionRequest(region, ReplacementMode.NUMBERED)])
    rep = result.reports[0]
    assert rep.status is RegionStatus.OPAQUE_FALLBACK
    assert rep.verification == "leak_detected"
    assert result.state is OutputState.DEGRADED
    after = ocr_backend.detect(result.image)
    assert not any(text_matches(w.text, sample.texts[0].text) for w in after.words)


def test_render_exception_falls_back_to_opaque(ocr_backend, font_library, monkeypatch):
    sample = generate_sample(3, font_library, background="gradient")
    pipe = _pipeline(ocr_backend, font_library)
    region = _find(pipe.analyze(sample.image_bgr).ocr.words, sample.texts[0].text)[0]

    def boom(*a, **k):
        raise RuntimeError("injected")

    monkeypatch.setattr(pipe.renderer, "render", boom)
    result = pipe.protect(sample.image_bgr, [RegionRequest(region, ReplacementMode.NUMBERED)])
    assert result.reports[0].status is RegionStatus.OPAQUE_FALLBACK
    after = ocr_backend.detect(result.image)
    assert not any(text_matches(w.text, sample.texts[0].text) for w in after.words)


class _BrokenOcr(OcrBackend):
    name = "broken"

    def warmup(self):
        raise OcrUnavailableError("injected")

    def detect(self, image_bgr):
        raise OcrUnavailableError("injected")


def test_ocr_unavailable_manual_zone_still_protected(font_library):
    sample = generate_sample(4, font_library, background="solid")
    pipe = StaticImagePipeline(AppConfig(), ocr=_BrokenOcr(), fonts=font_library)
    with pytest.raises(OcrUnavailableError):
        pipe.analyze(sample.image_bgr)
    gt = sample.texts[0]
    manual = TextRegion.manual(gt.rect.pad(3))
    result = pipe.protect(sample.image_bgr, [RegionRequest(manual, ReplacementMode.PLACEHOLDER)])
    rep = result.reports[0]
    assert rep.status in (RegionStatus.REPLACED, RegionStatus.OPAQUE_FALLBACK)
    assert rep.verification in ("unavailable", "skipped_no_text")
    r = gt.rect
    assert not np.array_equal(result.image[r.to_slices()], sample.image_bgr[r.to_slices()])


def test_invalid_frame_returns_safe_slate(font_library):
    pipe = StaticImagePipeline(AppConfig(), ocr=_BrokenOcr(), fonts=font_library)
    bad = np.zeros((10, 10), np.uint8)  # wrong shape
    region = TextRegion.manual(Rect(1, 1, 4, 4))
    result = pipe.protect(bad, [RegionRequest(region, ReplacementMode.NUMBERED)])
    assert result.state is OutputState.BLOCKED
    assert result.image.ndim == 3


def test_region_outside_image_is_blocked_not_ignored(font_library):
    sample = generate_sample(5, font_library, background="solid")
    pipe = StaticImagePipeline(AppConfig(), ocr=_BrokenOcr(), fonts=font_library)
    region = TextRegion.manual(Rect(5000, 5000, 10, 10))
    result = pipe.protect(sample.image_bgr, [RegionRequest(region, ReplacementMode.NUMBERED)])
    assert result.state is OutputState.BLOCKED


def test_no_selection_is_reported_as_such(font_library):
    sample = generate_sample(6, font_library)
    pipe = StaticImagePipeline(AppConfig(), ocr=_BrokenOcr(), fonts=font_library)
    result = pipe.protect(sample.image_bgr, [])
    assert result.state is OutputState.UNPROTECTED_BY_USER


def test_reconstruction_never_clones_other_text(ocr_backend, font_library):
    """A textured background must not be rebuilt by copying a neighbouring name."""
    from PIL import Image
    from streamguard.testing.synthetic import draw_text, make_background

    clean = make_background("texture", (520, 200), np.random.default_rng(11))
    img = Image.fromarray(clean[:, :, ::-1].copy())
    font = font_library.default_bold()
    draw_text(img, (30, 40), "Brickfall", font, 34, (255, 255, 255))
    draw_text(img, (30, 100), "Orbitron5", font, 34, (255, 255, 255))
    image = np.asarray(img)[:, :, ::-1].copy()
    pipe = _pipeline(ocr_backend, font_library)
    analysis = pipe.analyze(image)
    target = _find(analysis.ocr.words, "Brickfall")[0]
    result = pipe.protect(image, [RegionRequest(target, ReplacementMode.NUMBERED)],
                          known_regions=analysis.ocr.words)
    after = ocr_backend.detect(result.image)
    hits = [w for w in after.words if text_matches(w.text, "Orbitron5")]
    assert len(hits) == 1, "the other name was duplicated or lost"
    assert not any(text_matches(w.text, "Brickfall") for w in after.words)


def test_ocr_runs_without_network(monkeypatch, font_library):
    """Zero-cost/privacy: a fresh OCR engine must work with every socket connection refused."""
    import socket

    from streamguard.ocr.rapidocr_backend import RapidOcrBackend

    def refuse(*a, **k):
        raise OSError("network disabled by test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    backend = RapidOcrBackend()
    sample = generate_sample(7, font_library, background="solid")
    res = backend.detect(sample.image_bgr)
    assert any(text_matches(w.text, sample.texts[0].text) for w in res.words)
