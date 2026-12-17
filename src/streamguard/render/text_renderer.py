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
    def __init__(self, fonts: FontLibrary):
        self.fonts = fonts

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
        avail = max(4, max_rect.x2 - anchor.x - 1)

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
        lw, lh = (r - l) + 2 * margin, (b - t) + 2 * margin
        layer = Image.new("RGBA", (max(1, lw), max(1, lh)), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        ox, oy = margin - l, margin - t
        if st.shadow_rgb is not None:
            d.text((ox + sdx, oy + sdy), text, font=font, fill=st.shadow_rgb + (255,),
                   stroke_width=stroke, stroke_fill=st.shadow_rgb + (255,))
        if stroke:
            d.text((ox, oy), text, font=font, fill=st.fill_rgb + (255,), stroke_width=stroke,
                   stroke_fill=st.outline_rgb + (255,))
        else:
            d.text((ox, oy), text, font=font, fill=st.fill_rgb + (255,))
        arr = np.asarray(layer).astype(np.float32)
        if condense < 1.0:
            arr = cv2.resize(arr, (max(1, int(round(arr.shape[1] * condense))), arr.shape[0]),
                             interpolation=cv2.INTER_AREA)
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
        alpha = src[..., 3:4] / 255.0
        rgb = src[..., :3][..., ::-1]  # RGBA -> BGR
        region = out[dst.to_slices()].astype(np.float32)
        out[dst.to_slices()] = np.clip(region * (1 - alpha) + rgb * alpha, 0, 255).astype(np.uint8)
        return out, RenderInfo(fitted, float(scale), int(size), cand.name, float(condense))
