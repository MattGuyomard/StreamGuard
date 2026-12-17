"""Estimate the visual style of a text region from the composited frame.

Everything is estimated from pixels. A composite image does not contain the original
font, layer order or exact effects, so every property here is an estimate with a
confidence, never a guaranteed reproduction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import cv2
import numpy as np

from streamguard.core.geometry import Rect
from streamguard.core.types import TextRegion
from streamguard.style.fonts import FontLibrary, FontMatch, FontMatcher, size_for_ink_height

RGB = tuple[int, int, int]


class BackgroundKind(str, Enum):
    UNIFORM = "uniform"
    GRADIENT = "gradient"
    TEXTURED = "textured"


@dataclass(slots=True)
class TextStyle:
    fill_rgb: RGB
    background_rgb: RGB
    background_kind: BackgroundKind
    background_noise: float
    ink_height_px: float
    stroke_width_px: float
    bold: bool
    outline_rgb: RGB | None = None
    outline_width_px: int = 0
    shadow_rgb: RGB | None = None
    shadow_offset_px: tuple[int, int] = (0, 0)
    angle_deg: float = 0.0
    alignment: str = "left"
    font: FontMatch | None = None
    contrast: float = 0.0
    confidence: float = 0.0
    notes: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        """Diagnostic summary. Contains no text content."""
        return {
            "fill_rgb": self.fill_rgb,
            "background_rgb": self.background_rgb,
            "background_kind": self.background_kind.value,
            "background_noise": round(self.background_noise, 1),
            "ink_height_px": round(self.ink_height_px, 1),
            "stroke_width_px": round(self.stroke_width_px, 2),
            "bold": self.bold,
            "outline_rgb": self.outline_rgb,
            "outline_width_px": self.outline_width_px,
            "shadow_rgb": self.shadow_rgb,
            "shadow_offset_px": self.shadow_offset_px,
            "angle_deg": round(self.angle_deg, 1),
            "font": self.font.font.name if self.font else None,
            "font_score": round(self.font.score, 3) if self.font else None,
            "font_size_px": self.font.size_px if self.font else None,
            "contrast": round(self.contrast, 1),
            "confidence": round(self.confidence, 3),
            "notes": list(self.notes),
        }


@dataclass(slots=True)
class StyleAnalysis:
    style: TextStyle
    crop: Rect  # analysis window, image coordinates
    inner: Rect  # region rect, image coordinates
    ink_mask: np.ndarray  # uint8 0/255, crop-sized: fill glyph pixels
    foreground_mask: np.ndarray  # uint8 0/255, crop-sized: fill + outline + shadow
    background_model: np.ndarray  # float32 BGR, crop-sized estimate of the clean background
    ink_rect: Rect  # bbox of fill pixels, image coordinates (empty if none)
    foreground_rect: Rect  # bbox of all foreground pixels, image coordinates


def _bgr_to_rgb(c) -> RGB:
    return (int(round(c[2])), int(round(c[1])), int(round(c[0])))


def _bbox(mask: np.ndarray, offset: tuple[int, int]) -> Rect:
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return Rect(0, 0, 0, 0)
    return Rect(int(xs.min()) + offset[0], int(ys.min()) + offset[1],
                int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1))


def _shift(mask: np.ndarray, dx: int, dy: int) -> np.ndarray:
    out = np.zeros_like(mask)
    h, w = mask.shape
    xs0, xs1 = max(0, dx), min(w, w + dx)
    ys0, ys1 = max(0, dy), min(h, h + dy)
    out[ys0:ys1, xs0:xs1] = mask[ys0 - dy : ys1 - dy, xs0 - dx : xs1 - dx]
    return out


class StyleAnalyzer:
    UNIFORM_NOISE = 7.0
    MIN_FG_PIXELS = 8

    def __init__(self, fonts: FontLibrary | None = None, match_fonts: bool = True):
        self.fonts = fonts or FontLibrary([])
        self.matcher = FontMatcher(self.fonts) if match_fonts else None

    # ------------------------------------------------------------------ background
    def _background_model(self, patch: np.ndarray, ring: np.ndarray):
        """Robust plane fit on the ring around the text (text spill/shadows are outliers)."""
        h, w = ring.shape
        ys, xs = np.nonzero(ring)
        samples = patch[ys, xs]
        median = np.median(samples, axis=0)
        dev = np.linalg.norm(samples - median, axis=1)
        mad = float(np.median(dev)) + 1e-3
        keep = dev <= max(12.0, 3.0 * mad)
        if keep.sum() >= 12:
            ys, xs, samples = ys[keep], xs[keep], samples[keep]
            median = np.median(samples, axis=0)
        flat_noise = float(np.mean(np.std(samples, axis=0)))
        a = np.column_stack([xs, ys, np.ones_like(xs)]).astype(np.float32)
        coef, *_ = np.linalg.lstsq(a, samples, rcond=None)
        resid = samples - a @ coef
        plane_noise = float(np.mean(np.std(resid, axis=0)))
        gy, gx = np.mgrid[0:h, 0:w]
        grid = np.stack([gx.ravel(), gy.ravel(), np.ones(h * w)], axis=1).astype(np.float32)
        model = (grid @ coef).reshape(h, w, 3).astype(np.float32)
        slope = float(np.abs(coef[:2]).max()) * max(h, w)
        if flat_noise < self.UNIFORM_NOISE and slope < 4.0:
            model = np.broadcast_to(median.astype(np.float32), patch.shape).copy()
            return model, BackgroundKind.UNIFORM, flat_noise, median
        if plane_noise < self.UNIFORM_NOISE:
            return model, BackgroundKind.GRADIENT, plane_noise, median
        return model, BackgroundKind.TEXTURED, plane_noise, median

    # ------------------------------------------------------------------ analysis
    def analyze(self, image_bgr: np.ndarray, region: TextRegion,
                font_hint: FontMatch | None = None, keep_hint_size: bool = False) -> StyleAnalysis:
        """``font_hint`` (e.g. cached per video track) skips the font search; only the
        size is re-fitted to the measured ink height."""
        H, W = image_bgr.shape[:2]
        inner = region.rect.clip(W, H)
        if inner.is_empty:
            raise ValueError("region outside image")
        pad = max(4, int(round(inner.h * 0.4)))
        crop = inner.pad(pad).clip(W, H)
        patch = image_bgr[crop.to_slices()].astype(np.float32)
        ch, cw = patch.shape[:2]
        ix, iy = inner.x - crop.x, inner.y - crop.y

        zone = np.zeros((ch, cw), bool)  # where glyph pixels may be
        hx = max(2, int(round(inner.h * 0.2)))  # OCR word boxes are approximate horizontally
        z = Rect(ix, iy, inner.w, inner.h).pad(hx, 2).clip(cw, ch)
        zone[z.to_slices()] = True
        ring = ~zone
        if ring.sum() < 20:  # region fills the crop (image edge): use its border pixels
            ring = np.zeros((ch, cw), bool)
            ring[[0, -1], :] = True
            ring[:, [0, -1]] = True

        model, kind, noise, bg_median = self._background_model(patch, ring)
        dist = np.linalg.norm(patch - model, axis=2)
        ring_d = dist[ring]
        thr = max(22.0, float(np.percentile(ring_d, 97)) * 1.15 if ring_d.size else 22.0)
        fg = (dist > thr) & zone
        n, labels, stats, _ = cv2.connectedComponentsWithStats(fg.astype(np.uint8), connectivity=8)
        min_area = 3 if kind is not BackgroundKind.TEXTURED else max(3, int((inner.h * 0.06) ** 2))
        for i in range(1, n):
            if stats[i, cv2.CC_STAT_AREA] < min_area:
                fg[labels == i] = False

        notes: list[str] = []
        bg_rgb = _bgr_to_rgb(bg_median)
        angle = region.angle_deg if abs(region.angle_deg) >= 1.0 else 0.0
        empty_mask = np.zeros((ch, cw), np.uint8)
        if fg.sum() < self.MIN_FG_PIXELS:
            notes.append("no foreground found: style is a guess")
            lum = 0.299 * bg_median[2] + 0.587 * bg_median[1] + 0.114 * bg_median[0]
            fill = (255, 255, 255) if lum < 128 else (0, 0, 0)
            style = TextStyle(fill, bg_rgb, kind, noise, inner.h * 0.7, 0.0, False,
                              angle_deg=angle, confidence=0.05, notes=notes)
            if self.matcher:
                style.font = self.matcher.match(None, empty_mask, style.ink_height_px)
            return StyleAnalysis(style, crop, inner, empty_mask, empty_mask, model,
                                 Rect(0, 0, 0, 0), Rect(0, 0, 0, 0))

        pix = patch[fg]
        fill_mask = fg.copy()
        effect_mask = np.zeros_like(fg)
        fill_bgr = np.median(pix, axis=0)
        outline_rgb = shadow_rgb = None
        outline_w = 0
        shadow_off = (0, 0)

        if len(pix) >= 2 * self.MIN_FG_PIXELS:
            crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
            _, lab, centers = cv2.kmeans(pix.astype(np.float32), 2, None, crit, 3, cv2.KMEANS_PP_CENTERS)
            lab = lab.ravel()
            if np.linalg.norm(centers[0] - centers[1]) > 45:
                dt = cv2.distanceTransform(fg.astype(np.uint8), cv2.DIST_L2, 3)[fg]
                interior = [dt[lab == k].mean() if (lab == k).any() else 0 for k in (0, 1)]
                f_k = int(np.argmax(interior))
                e_k = 1 - f_k
                f_c, e_c = centers[f_k], centers[e_k]
                frac_e = float((lab == e_k).mean())
                # Antialiasing pixels are blends of fill and background: reject them.
                fb = f_c - bg_median
                t = float(np.dot(e_c - bg_median, fb) / max(1e-6, np.dot(fb, fb)))
                resid = float(np.linalg.norm(e_c - (bg_median + t * fb)))
                is_blend = resid < 35 and -0.05 < t < 1.05
                if frac_e > 0.08 and not is_blend:
                    ys, xs = np.nonzero(fg)
                    fill_mask = np.zeros_like(fg)
                    effect_mask = np.zeros_like(fg)
                    fill_mask[ys[lab == f_k], xs[lab == f_k]] = True
                    effect_mask[ys[lab == e_k], xs[lab == e_k]] = True
                    fill_bgr = np.median(patch[fill_mask], axis=0)
                    e_bgr = np.median(patch[effect_mask], axis=0)
                    best_cov, best_s = 0.0, (0, 0)
                    n_e = max(1, int(effect_mask.sum()))
                    for dy in range(-5, 6):
                        for dx in range(-5, 6):
                            if dx == 0 and dy == 0:
                                continue
                            cov = float((effect_mask & _shift(fill_mask, dx, dy)).sum()) / n_e
                            if cov > best_cov:
                                best_cov, best_s = cov, (dx, dy)
                    if best_cov > 0.62:
                        shadow_rgb, shadow_off = _bgr_to_rgb(e_bgr), best_s
                    else:
                        er = cv2.erode(fill_mask.astype(np.uint8), np.ones((3, 3), np.uint8))
                        perim = max(1, int(fill_mask.sum() - er.astype(bool).sum()))
                        outline_rgb = _bgr_to_rgb(e_bgr)
                        outline_w = int(np.clip(round(effect_mask.sum() / perim), 1, 8))
                else:
                    # Prefer the high-contrast cluster as the glyph colour (antialias is the other).
                    d0 = np.linalg.norm(centers[0] - bg_median)
                    d1 = np.linalg.norm(centers[1] - bg_median)
                    k = 0 if d0 >= d1 else 1
                    sel = lab == k
                    if sel.sum() >= self.MIN_FG_PIXELS:
                        fill_bgr = np.median(pix[sel], axis=0)

        # Keep only pixels close to the glyph colour: on textured backgrounds the raw
        # foreground also contains background detail that would inflate size estimates.
        tol = max(30.0, 0.4 * float(np.linalg.norm(fill_bgr - bg_median)))
        near_fill = np.linalg.norm(patch - fill_bgr, axis=2) < tol
        refined = fill_mask & near_fill
        if refined.sum() >= self.MIN_FG_PIXELS:
            fill_mask = refined
        ys = np.nonzero(fill_mask)[0]
        if len(ys):
            counts = np.bincount(ys, minlength=ch)
            rows = np.nonzero(counts >= max(1, 0.03 * counts.max()))[0]
            ink_h = float(rows.max() - rows.min() + 1)
            ink_h = min(ink_h, float(inner.h) + 2)
        else:
            ink_h = inner.h * 0.7
        contours, _ = cv2.findContours(fill_mask.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        perimeter = sum(cv2.arcLength(c, True) for c in contours)
        stroke = float(2 * fill_mask.sum() / perimeter) if perimeter > 0 else 0.0
        bold = ink_h > 0 and stroke / ink_h > 0.14

        ink_mask = fill_mask.astype(np.uint8) * 255
        fg_mask = fg.astype(np.uint8) * 255
        fill_rgb = _bgr_to_rgb(fill_bgr)
        contrast = float(np.linalg.norm(fill_bgr - bg_median))
        frac = float(fg.sum()) / max(1, zone.sum())
        conf = min(1.0, contrast / 120.0)
        conf *= 1.0 if 0.03 <= frac <= 0.75 else 0.4
        if kind is BackgroundKind.TEXTURED:
            conf *= 0.75
            notes.append("textured background: glyph mask may include background detail")

        font = None
        if font_hint is not None and keep_hint_size:
            font = font_hint
        elif font_hint is not None:
            size = size_for_ink_height(region.text or "H", font_hint.font.path, ink_h)
            font = FontMatch(font_hint.font, font_hint.score, size)
        elif self.matcher:
            font = self.matcher.match(region.text, ink_mask, ink_h)
            if font is not None and region.text:
                conf *= 0.6 + 0.4 * font.score
            if font is not None and font.score < 0.55 and region.text:
                notes.append("no close font in the local library")

        style = TextStyle(
            fill_rgb=fill_rgb, background_rgb=bg_rgb, background_kind=kind, background_noise=noise,
            ink_height_px=ink_h, stroke_width_px=stroke, bold=bool(bold),
            outline_rgb=outline_rgb, outline_width_px=outline_w,
            shadow_rgb=shadow_rgb, shadow_offset_px=shadow_off,
            angle_deg=angle, font=font, contrast=contrast, confidence=float(conf), notes=notes,
        )
        off = (crop.x, crop.y)
        return StyleAnalysis(style, crop, inner, ink_mask, fg_mask, model,
                             _bbox(fill_mask, off), _bbox(fg, off))
