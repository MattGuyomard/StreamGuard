import numpy as np
import pytest
from PIL import Image

from streamguard.core.geometry import Rect
from streamguard.core.types import RegionLevel, RegionSource, TextRegion
from streamguard.style.analyzer import BackgroundKind, StyleAnalyzer
from streamguard.testing.synthetic import draw_text, make_background
from tests.conftest import color_distance


def _region(rect: Rect, text: str | None) -> TextRegion:
    return TextRegion("t1", rect.as_polygon(), text, 1.0, RegionSource.OCR, RegionLevel.WORD)


def _canvas(kind="solid", seed=1, size=(400, 120)):
    rng = np.random.default_rng(seed)
    return make_background(kind, size, rng)


def _draw(clean, font, text, size, fill, outline=None, ow=0, shadow=None, so=(0, 0)):
    img = Image.fromarray(clean[:, :, ::-1].copy())
    rect, ink_h = draw_text(img, (30, 30), text, font, size, fill, outline, ow, shadow, so)
    return np.asarray(img)[:, :, ::-1].copy(), rect, ink_h


def test_plain_text_on_solid_background(font_library):
    font = font_library.default()
    clean = np.full((120, 400, 3), (40, 30, 20), np.uint8)  # BGR
    img, rect, ink_h = _draw(clean, font, "NightWolf", 36, (250, 220, 60))
    res = StyleAnalyzer(font_library).analyze(img, _region(rect.pad(2), "NightWolf"))
    s = res.style
    assert color_distance(s.fill_rgb, (250, 220, 60)) < 30
    assert color_distance(s.background_rgb, (20, 30, 40)) < 6
    assert s.background_kind is BackgroundKind.UNIFORM
    assert abs(s.ink_height_px - ink_h) <= 3
    assert s.outline_rgb is None
    assert s.shadow_rgb is None
    assert 0.0 <= s.confidence <= 1.0
    assert res.ink_mask.shape[:2] == (res.crop.h, res.crop.w)


def test_outline_detected(font_library):
    font = font_library.default_bold()
    clean = np.full((120, 400, 3), (140, 120, 100), np.uint8)
    img, rect, _ = _draw(clean, font, "LunaFox", 40, (255, 255, 255), outline=(0, 0, 0), ow=3)
    s = StyleAnalyzer(font_library).analyze(img, _region(rect.pad(2), "LunaFox")).style
    assert s.outline_rgb is not None
    assert color_distance(s.outline_rgb, (0, 0, 0)) < 60
    assert color_distance(s.fill_rgb, (255, 255, 255)) < 40
    assert 1 <= s.outline_width_px <= 5


def test_drop_shadow_detected(font_library):
    font = font_library.default_bold()
    clean = np.full((120, 400, 3), (150, 150, 150), np.uint8)
    img, rect, _ = _draw(clean, font, "Kettle77", 40, (255, 240, 120), shadow=(0, 0, 0), so=(3, 3))
    s = StyleAnalyzer(font_library).analyze(img, _region(rect.pad(2), "Kettle77")).style
    assert s.shadow_rgb is not None
    dx, dy = s.shadow_offset_px
    assert dx > 0 and dy > 0


def test_gradient_and_texture_background_kinds(font_library):
    font = font_library.default()
    grad = _canvas("gradient", seed=3)
    img, rect, _ = _draw(grad, font, "ZeroGrav", 34, (255, 255, 255))
    s = StyleAnalyzer(font_library).analyze(img, _region(rect.pad(2), "ZeroGrav")).style
    assert s.background_kind in (BackgroundKind.GRADIENT, BackgroundKind.UNIFORM)

    tex = _canvas("texture", seed=4)
    img, rect, _ = _draw(tex, font, "ZeroGrav", 34, (255, 255, 255))
    s = StyleAnalyzer(font_library).analyze(img, _region(rect.pad(2), "ZeroGrav")).style
    assert s.background_kind is BackgroundKind.TEXTURED


def test_font_match_prefers_correct_family(font_library):
    names = {c.name for c in font_library.candidates}
    if not {"Consolas", "Arial"} <= names:
        pytest.skip("needs Consolas and Arial")
    consolas = next(c for c in font_library.candidates if c.name == "Consolas")
    clean = np.full((120, 500, 3), (20, 20, 20), np.uint8)
    img, rect, _ = _draw(clean, consolas, "Orbitron5_mm", 36, (230, 230, 230))
    s = StyleAnalyzer(font_library).analyze(img, _region(rect.pad(2), "Orbitron5_mm")).style
    assert s.font is not None
    assert s.font.font.name.startswith("Consolas") or s.font.font.name == "Lucida Console"


def test_manual_region_without_text(font_library):
    clean = np.full((120, 400, 3), (40, 30, 20), np.uint8)
    img, rect, _ = _draw(clean, font_library.default(), "Mossback", 30, (255, 255, 255))
    s = StyleAnalyzer(font_library).analyze(img, _region(rect.pad(3), None)).style
    assert color_distance(s.fill_rgb, (255, 255, 255)) < 40


def test_empty_region_is_low_confidence(font_library):
    clean = np.full((120, 400, 3), (40, 30, 20), np.uint8)
    s = StyleAnalyzer(font_library).analyze(clean, _region(Rect(50, 40, 80, 30), None)).style
    assert s.confidence < 0.3
