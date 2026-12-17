"""Remove the original text and rebuild the background under it.

Strategy by background kind (estimated by the style analyzer):
* uniform  -> fill with the estimated colour (deterministic, exact on flat panels)
* gradient -> fill with the fitted linear background model
* textured -> OpenCV Telea inpainting restricted to a local window

The removal mask is deliberately conservative: the whole (padded) region box plus the
dilated foreground (glyphs, outline, shadow). Anything readable must be inside it.
A residual check flags reconstructions where text-coloured pixels remain; the caller
must then switch to the opaque fallback.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from streamguard.core.geometry import Rect
from streamguard.style.analyzer import BackgroundKind, StyleAnalysis


@dataclass(slots=True)
class ReconstructionResult:
    image: np.ndarray
    method: str
    residual_ratio: float  # share of masked pixels still close to the text colour
    quality_ok: bool


def mask_bbox(mask: np.ndarray) -> Rect:
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return Rect(0, 0, 0, 0)
    return Rect(int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1))


def build_removal_mask(shape: tuple[int, ...], analysis: StyleAnalysis, pad_ratio: float = 0.15,
                       stroke_pad_ratio: float = 0.20) -> np.ndarray:
    """Pixels to rebuild. On a textured background the mask follows the glyph strokes
    (foreground incl. outline/shadow, dilated by ``stroke_pad_ratio`` of the ink height)
    instead of the whole box: the background between letters is kept as is, which is what
    the clean background was. Uniform and gradient fills are exact, so they keep the box
    (safer, no visible difference). Low-confidence or empty segmentation keeps the box."""
    H, W = shape[:2]
    ink_h = max(analysis.style.ink_height_px, analysis.inner.h * 0.5)
    p = max(2, int(round(ink_h * pad_ratio)))
    mask = np.zeros((H, W), bool)
    fg_px = int(np.count_nonzero(analysis.foreground_mask))
    strokes = (analysis.style.background_kind is BackgroundKind.TEXTURED and fg_px >= 20
               and analysis.style.confidence >= 0.3)
    if strokes:
        ps = max(2, int(round(ink_h * stroke_pad_ratio)))
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ps + 1, 2 * ps + 1))
        mask[analysis.crop.to_slices()] = cv2.dilate(analysis.foreground_mask, k) > 0
        return mask
    box = analysis.inner.pad(p).clip(W, H)
    mask[box.to_slices()] = True
    if analysis.foreground_mask.any():
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * p + 1, 2 * p + 1))
        fg = cv2.dilate(analysis.foreground_mask, k) > 0
        c = analysis.crop
        mask[c.to_slices()] |= fg
        fr = analysis.foreground_rect.pad(p).clip(W, H)
        mask[fr.to_slices()] = True
    return mask


def opaque_fill(image: np.ndarray, rect: Rect, color_bgr: tuple[int, int, int]) -> np.ndarray:
    out = image.copy()
    H, W = out.shape[:2]
    r = rect.clip(W, H)
    out[r.to_slices()] = color_bgr
    return out


class Reconstructor:
    RESIDUAL_LIMIT = 0.02

    def remove(self, image: np.ndarray, mask: np.ndarray, analysis: StyleAnalysis,
               forbidden: np.ndarray | None = None) -> ReconstructionResult:
        """``forbidden``: pixels that must never be used as a texture source (other text)."""
        out = image.copy()
        H, W = image.shape[:2]
        style = analysis.style
        kind = style.background_kind
        crop = analysis.crop
        in_crop = np.zeros_like(mask)
        in_crop[crop.to_slices()] = True
        outside_model = mask & ~in_crop

        if kind is BackgroundKind.UNIFORM:
            r, g, b = style.background_rgb
            out[mask] = (b, g, r)
            method = "uniform_fill"
        elif kind is BackgroundKind.GRADIENT and not outside_model.any():
            model = np.clip(np.rint(analysis.background_model), 0, 255).astype(np.uint8)
            sub = mask[crop.to_slices()]
            region = out[crop.to_slices()]
            region[sub] = model[sub]
            method = "gradient_fill"
        elif (cloned := self._patch_clone(image, mask, forbidden)) is not None:
            out = cloned
            method = "patch_clone"
        else:
            box = mask_bbox(mask)
            radius = max(3, int(round(style.ink_height_px * 0.15)))
            win = box.pad(radius * 3).clip(W, H)
            sl = win.to_slices()
            m8 = mask[sl].astype(np.uint8) * 255
            filled = cv2.inpaint(np.ascontiguousarray(image[sl]), m8, radius, cv2.INPAINT_TELEA)
            # Telea output is smooth; re-inject the fine grain measured around the mask so the
            # filled area does not read as a blurred smudge on noisy backgrounds.
            src = image[sl].astype(np.float32)
            hf = src - cv2.GaussianBlur(src, (0, 0), 1.2)
            grain = float(np.std(hf[~mask[sl]])) if (~mask[sl]).any() else 0.0
            if grain > 2.0:
                rng = np.random.default_rng(int(box.x * 7919 + box.y))
                noise = rng.normal(0.0, grain, filled.shape).astype(np.float32)
                filled = np.clip(filled.astype(np.float32) + noise, 0, 255).astype(np.uint8)
            region = out[sl]
            sel = mask[sl]
            region[sel] = filled[sel]
            method = "inpaint_telea"

        residual = self.residual_ratio(out, mask, style.fill_rgb, style.background_rgb)
        return ReconstructionResult(out, method, residual, residual <= self.RESIDUAL_LIMIT)

    @staticmethod
    def _patch_clone(image: np.ndarray, mask: np.ndarray, forbidden: np.ndarray | None = None,
                     band: int = 4) -> np.ndarray | None:
        """Exemplar fill for textured backgrounds: copy the neighbouring patch whose border
        best matches the border of the masked box, then feather the seam.

        Keeps the texture's grain (Telea smooths it into a visible smudge). Returns None
        when no clean neighbouring patch exists (e.g. against the frame edge).
        """
        H, W = image.shape[:2]
        box = mask_bbox(mask)
        if box.is_empty:
            return None
        tgt = box.pad(band).clip(W, H)
        if tgt.w < 2 * band + 2 or tgt.h < 2 * band + 2:
            return None
        ring = np.ones((tgt.h, tgt.w), bool)
        ring[band:-band, band:-band] = False
        tgt_px = image[tgt.to_slices()].astype(np.float32)
        ring_std = float(np.mean(np.std(tgt_px[ring], axis=0)))
        best, best_cost = None, None
        gap = 2
        offsets = []
        for k in (1, 2, 3):
            ky, kx = k * (tgt.h + gap), k * (tgt.w + gap)
            offsets += [(0, -ky), (0, ky), (-kx, 0), (kx, 0)]
            for fx in (-0.5, 0.5):  # diagonal neighbours, half a box sideways
                offsets += [(int(fx * tgt.w), -ky), (int(fx * tgt.w), ky)]
        for dx, dy in offsets:
            src = Rect(tgt.x + dx, tgt.y + dy, tgt.w, tgt.h)
            if src.clip(W, H) != src or mask[src.to_slices()].any():
                continue
            if forbidden is not None and forbidden[src.to_slices()].any():
                continue  # never clone pixels that belong to another text (could be a name)
            src_px = image[src.to_slices()].astype(np.float32)
            # Reject sources with more structure than the surrounding texture (unknown text, UI).
            if float(np.mean(np.std(src_px[~ring], axis=0))) > 1.6 * ring_std + 4:
                continue
            cost = float(np.mean((src_px[ring] - tgt_px[ring]) ** 2))
            if best_cost is None or cost < best_cost:
                best, best_cost = src, cost
        if best is None:
            return None
        src_px = image[best.to_slices()].astype(np.float32)
        # Remove the low-frequency colour difference so the patch blends into the target area.
        shift = np.median(tgt_px[ring], axis=0) - np.median(src_px[ring], axis=0)
        patch = src_px + shift
        sub_mask = mask[tgt.to_slices()].astype(np.float32)
        # Feather the seam *inside* the mask: its outer pixels are background (the mask is
        # dilated beyond the glyphs), so a partial blend there cannot reveal text.
        inner = cv2.erode(sub_mask, np.ones((3, 3), np.uint8), iterations=2)
        alpha = np.maximum(cv2.GaussianBlur(inner, (5, 5), 0), inner)
        alpha = (alpha * (sub_mask > 0))[..., None]
        blended = tgt_px * (1 - alpha) + patch * alpha
        out = image.copy()
        region = out[tgt.to_slices()]
        sel = sub_mask > 0
        region[sel] = np.clip(blended[sel], 0, 255).astype(np.uint8)
        return out

    @staticmethod
    def residual_ratio(image: np.ndarray, mask: np.ndarray, fill_rgb, background_rgb) -> float:
        if not mask.any():
            return 0.0
        fill = np.array(fill_rgb[::-1], np.float32)
        bg = np.array(background_rgb[::-1], np.float32)
        tol = max(20.0, 0.35 * float(np.linalg.norm(fill - bg)))
        d = np.linalg.norm(image[mask].astype(np.float32) - fill, axis=1)
        return float((d < tol).mean())
