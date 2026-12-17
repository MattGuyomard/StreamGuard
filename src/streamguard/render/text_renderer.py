"""Render replacement text in the estimated style of the original.

The replacement is placed on the original glyph box (cap top, left bearing), drawn
with the matched local font, estimated colours, outline and shadow, then clipped to
the cleared zone so neighbouring UI is not touched. Long aliases are condensed and
then reduced; ``fitted=False`` tells the caller the result is degraded.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageDraw

from streamguard.core.errors import StreamGuardError
from streamguard.core.geometry import Rect
from streamguard.style.analyzer import StyleAnalysis
from streamguard.style.fonts import FontLibrary, load_font

MIN_CONDENSE = 0.8
MIN_SIZE_RATIO = 0.6


class RenderError(StreamGuardError):
    pass


@dataclass(slots=True)
class RenderInfo:
    fitted: bool
    scale: float  # available width / natural width (>=1 means it fits naturally)
    font_size: int
    font_name: str
    condense: float


class TextRenderer:
    def __init__(self, fonts: FontLibrary, cache_size: int = 512):
        self.fonts = fonts
        # Rendered alias layers (RGBA) by text + font + size + quantised colours: in video the
        # same alias is drawn on every frame; drawing it once saves the FreeType work (D045).
        self.cache_size = cache_size
        self._layers: dict = {}
        self.cache_hits = 0
        self.cache_misses = 0

    @staticmethod
    def _draw(text, font, bbox, margin, stroke, sdx, sdy, fill, outline, shadow, condense) -> np.ndarray:
        l, t, r, b = bbox
        lw, lh = (r - l) + 2 * margin, (b - t) + 2 * margin
        layer = Image.new("RGBA", (max(1, lw), max(1, lh)), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        ox, oy = margin - l, margin - t
        if shadow is not None:
            d.text((ox + sdx, oy + sdy), text, font=font, fill=shadow + (255,),
                   stroke_width=stroke, stroke_fill=shadow + (255,))
        if stroke:
            d.text((ox, oy), text, font=font, fill=fill + (255,), stroke_width=stroke,
                   stroke_fill=outline + (255,))
        else:
            d.text((ox, oy), text, font=font, fill=fill + (255,))
        arr = np.asarray(layer).astype(np.float32)
        if condense < 1.0:
            arr = cv2.resize(arr, (max(1, int(round(arr.shape[1] * condense))), arr.shape[0]),
                             interpolation=cv2.INTER_AREA)
        arr.setflags(write=False)
        return arr

    def _font(self, analysis: StyleAnalysis):
        st = analysis.style
        if st.font is not None:
            return st.font.font, st.font.size_px
        cand = self.fonts.default_bold() if st.bold else self.fonts.default()
        if cand is None:
            raise RenderError("no font available for rendering")
        return cand, max(6, int(round(st.ink_height_px / 0.72)))

    def render(self, base_bgr: np.ndarray, text: str, analysis: StyleAnalysis,
               max_rect: Rect) -> tuple[np.ndarray, RenderInfo]:
        st = analysis.style
        cand, size = self._font(analysis)
        stroke = st.outline_width_px if st.outline_rgb is not None else 0
        sdx, sdy = st.shadow_offset_px if st.shadow_rgb is not None else (0, 0)
        anchor = analysis.ink_rect if not analysis.ink_rect.is_empty else analysis.inner
        # Width: up to the end of the original text (plus a small margin), never beyond the
        # cleared zone: the zone's padding can reach a neighbouring button or icon (D045).
        right = min(max_rect.x2, anchor.x2 + max(2, int(0.25 * anchor.h)))
        avail = max(4, right - anchor.x - 1)

        font = load_font(cand.path, size)
        l, t, r, b = font.getbbox(text, stroke_width=stroke)
        natural_w = (r - l) + abs(sdx)
        scale = avail / max(1, natural_w)
        condense = 1.0
        fitted = True
        if scale < 1.0:
            condense = max(scale, MIN_CONDENSE)
            remaining = scale / condense
            if remaining < 1.0:
                new_size = int(size * remaining)
                if remaining < MIN_SIZE_RATIO:
                    fitted = False
                    new_size = int(size * MIN_SIZE_RATIO)
                size = max(6, new_size)
                font = load_font(cand.path, size)
                l, t, r, b = font.getbbox(text, stroke_width=stroke)

        # Height validation: the replacement must fit its container vertically too
        # (stacked lines such as a display name over an @id must not overlap).
        if (b - t) > max_rect.h + 1 and max_rect.h > 4:
            size = max(6, int(size * max_rect.h / max(1, b - t)))
            font = load_font(cand.path, size)
            l, t, r, b = font.getbbox(text, stroke_width=stroke)
            fitted = fitted and size >= 6
        cap_top = font.getbbox("H")[1]
        margin = stroke + max(abs(sdx), abs(sdy)) + 4
        ox, oy = margin - l, margin - t
        q = lambda c: None if c is None else tuple(int(v) // 4 * 4 for v in c)  # noqa: E731
        key = (text, cand.path, size, stroke, sdx, sdy, q(st.fill_rgb),
               q(st.outline_rgb) if stroke else None, q(st.shadow_rgb), round(condense, 3))
        arr = self._layers.get(key)
        if arr is None:
            arr = self._draw(text, font, (l, t, r, b), margin, stroke, sdx, sdy, key[6], key[7], key[8], condense)
            if self.cache_size and arr.nbytes <= 64 << 20:
                while (len(self._layers) >= self.cache_size or
                       sum(a.nbytes for a in self._layers.values()) + arr.nbytes > 64 << 20):
                    self._layers.pop(next(iter(self._layers)))
                self._layers[key] = arr
            self.cache_misses += 1
        else:
            self.cache_hits += 1
        # Image position of the layer so that the glyph cap top / left bearing match the original.
        px = int(round(anchor.x - (margin) * condense + 0))  # layer x0 maps to glyph left - margin
        py = int(round(anchor.y - (oy + cap_top)))
        if abs(st.angle_deg) >= 1.0:
            M = cv2.getRotationMatrix2D((margin * condense, arr.shape[0] / 2), -st.angle_deg, 1.0)
            arr = cv2.warpAffine(arr, M, (arr.shape[1], arr.shape[0]), flags=cv2.INTER_LINEAR)

        out = base_bgr.copy()
        H, W = out.shape[:2]
        dst = Rect(px, py, arr.shape[1], arr.shape[0]).clip(W, H).intersection(max_rect.clip(W, H))
        if dst.is_empty:
            raise RenderError("replacement falls outside the cleared zone")
        sx, sy = dst.x - px, dst.y - py
        src = arr[sy : sy + dst.h, sx : sx + dst.w]
        alpha = src[..., 3:4].astype(np.float32) / np.float32(255)
        rgb = src[..., :3][..., ::-1]  # RGBA -> BGR
        region = out[dst.to_slices()].astype(np.float32)
        out[dst.to_slices()] = np.clip(region * (1 - alpha) + rgb * alpha, 0, 255).astype(np.uint8)
        return out, RenderInfo(fitted, float(scale), int(size), cand.name, float(condense))
