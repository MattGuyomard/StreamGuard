import numpy as np
from PIL import Image

from streamguard.core.geometry import Rect
from streamguard.core.types import RegionLevel, RegionSource, TextRegion
from streamguard.reconstruction.inpaint import Reconstructor, build_removal_mask, opaque_fill
from streamguard.render.text_renderer import TextRenderer
from streamguard.style.analyzer import StyleAnalyzer
from streamguard.testing.synthetic import draw_text, make_background


def _setup(font_library, kind="solid", seed=2):
    clean = make_background(kind, (420, 120), np.random.default_rng(seed))
    img = Image.fromarray(clean[:, :, ::-1].copy())
    rect, _ = draw_text(img, (40, 35), "DarkShadow92", font_library.default(), 34, (255, 230, 90))
    image = np.asarray(img)[:, :, ::-1].copy()
    region = TextRegion("a", rect.pad(2).as_polygon(), "DarkShadow92", 1, RegionSource.OCR, RegionLevel.WORD)
    analysis = StyleAnalyzer(font_library).analyze(image, region)
    return clean, image, rect, analysis


def test_mask_covers_all_glyph_pixels(font_library):
    clean, image, rect, analysis = _setup(font_library)
    mask = build_removal_mask(image.shape, analysis)
    changed = np.any(np.abs(image.astype(int) - clean.astype(int)) > 10, axis=2)
    assert not np.any(changed & ~mask), "glyph pixels outside removal mask"


def test_uniform_removal_restores_background(font_library):
    clean, image, rect, analysis = _setup(font_library, "solid")
    mask = build_removal_mask(image.shape, analysis)
    res = Reconstructor().remove(image, mask, analysis)
    err = np.abs(res.image.astype(int) - clean.astype(int))[mask].mean()
    assert err < 3
    assert res.method == "uniform_fill"
    # pixels outside the mask are untouched
    assert np.array_equal(res.image[~mask], image[~mask])


def test_textured_removal_uses_inpainting_and_removes_text(font_library):
    clean, image, rect, analysis = _setup(font_library, "texture", seed=5)
    mask = build_removal_mask(image.shape, analysis)
    res = Reconstructor().remove(image, mask, analysis)
    assert res.method in ("inpaint_telea", "gradient_fill")
    fill = np.array([90, 230, 255])  # BGR of the text colour
    near_fill = np.linalg.norm(res.image.astype(int) - fill, axis=2) < 40
    assert near_fill[mask].mean() < 0.01
    assert np.array_equal(res.image[~mask], image[~mask])


def test_opaque_fill_hides_everything():
    img = np.random.default_rng(0).integers(0, 255, (50, 80, 3), np.uint8)
    out = opaque_fill(img, Rect(10, 10, 30, 20), (30, 26, 24))
    assert (out[10:30, 10:40] == (30, 26, 24)).all()
    assert np.array_equal(out[:10], img[:10])


def test_renderer_draws_in_estimated_colour_and_fits(font_library):
    clean, image, rect, analysis = _setup(font_library)
    mask = build_removal_mask(image.shape, analysis)
    base = Reconstructor().remove(image, mask, analysis).image
    out, info = TextRenderer(font_library).render(base, "Joueur 01", analysis, max_rect=mask_rect(mask))
    assert info.fitted
    diff = np.any(out != base, axis=2)
    assert diff.sum() > 50
    ys, xs = np.nonzero(diff)
    box = Rect(xs.min(), ys.min(), xs.max() - xs.min() + 1, ys.max() - ys.min() + 1)
    assert mask_rect(mask).pad(1).intersection(box) == box  # stays inside the cleared zone
    fill_bgr = np.array([90, 230, 255])
    assert (np.linalg.norm(out[diff].astype(int) - fill_bgr, axis=1) < 30).sum() > 30


def test_renderer_shrinks_long_alias(font_library):
    clean, image, rect, analysis = _setup(font_library)
    mask = build_removal_mask(image.shape, analysis)
    base = Reconstructor().remove(image, mask, analysis).image
    out, info = TextRenderer(font_library).render(base, "<Joueur> <Joueur> <Joueur>", analysis, max_rect=mask_rect(mask))
    assert info.scale < 1.0 or not info.fitted


def mask_rect(mask):
    ys, xs = np.nonzero(mask)
    return Rect(xs.min(), ys.min(), xs.max() - xs.min() + 1, ys.max() - ys.min() + 1)
