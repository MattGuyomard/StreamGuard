"""Local font library and font similarity matching.

Fonts come from two places only:
* ``assets/fonts`` (and any configured directory): fonts whose license allows bundling
  (e.g. SIL OFL). Each bundled font must be listed in docs/DEPENDENCIES.md.
* fonts already installed on the user's Windows system. They are *used* locally for
  rendering and never copied or redistributed.

No game font is ever extracted. Matching is an approximation: the matcher returns a
similarity score, not an identification of the original font.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Sequence

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# Common Windows UI/game-like families. Only files that exist are used.
SYSTEM_CANDIDATES: tuple[tuple[str, str, bool], ...] = (
    ("Arial", "arial.ttf", False),
    ("Arial Bold", "arialbd.ttf", True),
    ("Segoe UI", "segoeui.ttf", False),
    ("Segoe UI Semibold", "seguisb.ttf", True),
    ("Segoe UI Bold", "segoeuib.ttf", True),
    ("Verdana", "verdana.ttf", False),
    ("Verdana Bold", "verdanab.ttf", True),
    ("Tahoma", "tahoma.ttf", False),
    ("Tahoma Bold", "tahomabd.ttf", True),
    ("Trebuchet MS", "trebuc.ttf", False),
    ("Trebuchet MS Bold", "trebucbd.ttf", True),
    ("Calibri", "calibri.ttf", False),
    ("Calibri Bold", "calibrib.ttf", True),
    ("Bahnschrift", "bahnschrift.ttf", False),
    ("Impact", "impact.ttf", True),
    ("Consolas", "consola.ttf", False),
    ("Consolas Bold", "consolab.ttf", True),
    ("Lucida Console", "lucon.ttf", False),
    ("Georgia", "georgia.ttf", False),
)

FONT_EXTENSIONS = (".ttf", ".otf")


@dataclass(frozen=True, slots=True)
class FontCandidate:
    name: str
    path: str
    bold: bool
    origin: str  # "bundled" | "system"


@dataclass(frozen=True, slots=True)
class FontMatch:
    font: FontCandidate
    score: float  # 0..1 mask similarity, not a probability of identity
    size_px: int  # font size reproducing the measured ink height


def windows_font_dir() -> Path:
    return Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"


class FontLibrary:
    def __init__(self, candidates: Sequence[FontCandidate]):
        self.candidates: list[FontCandidate] = list(candidates)

    @staticmethod
    def discover(
        bundled_dirs: Iterable[str | os.PathLike[str]] = (),
        use_system_fonts: bool = True,
    ) -> "FontLibrary":
        found: list[FontCandidate] = []
        for d in bundled_dirs:
            p = Path(d)
            if not p.is_dir():
                continue
            for f in sorted(p.iterdir()):
                if f.suffix.lower() in FONT_EXTENSIONS:
                    stem = f.stem
                    found.append(FontCandidate(stem, str(f), "bold" in stem.lower(), "bundled"))
        if use_system_fonts:
            sysdir = windows_font_dir()
            for name, filename, bold in SYSTEM_CANDIDATES:
                f = sysdir / filename
                if f.is_file():
                    found.append(FontCandidate(name, str(f), bold, "system"))
        return FontLibrary(found)

    def default(self) -> FontCandidate | None:
        for c in self.candidates:
            if c.name in ("Arial", "Segoe UI"):
                return c
        return self.candidates[0] if self.candidates else None

    def default_bold(self) -> FontCandidate | None:
        for c in self.candidates:
            if c.name in ("Arial Bold", "Segoe UI Bold"):
                return c
        return self.default()


@lru_cache(maxsize=256)
def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, max(1, int(size)))


def render_text_mask(text: str, font_path: str, size: int) -> np.ndarray:
    """Binary (uint8 0/255) ink mask of ``text``, cropped to its ink bounding box."""
    font = load_font(font_path, size)
    left, top, right, bottom = font.getbbox(text)
    w, h = max(1, right - left + 4), max(1, bottom - top + 4)
    img = Image.new("L", (w, h), 0)
    ImageDraw.Draw(img).text((2 - left, 2 - top), text, font=font, fill=255)
    arr = np.asarray(img)
    return crop_to_ink(arr)


def crop_to_ink(mask: np.ndarray, threshold: int = 96) -> np.ndarray:
    ys, xs = np.nonzero(mask >= threshold)
    if len(xs) == 0:
        return np.zeros((1, 1), np.uint8)
    return (mask[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1] >= threshold).astype(np.uint8) * 255


def size_for_ink_height(text: str, font_path: str, ink_height: float) -> int:
    """Font size whose rendering of ``text`` has the requested ink height."""
    ref = 100
    m = render_text_mask(text, font_path, ref)
    h = m.shape[0]
    if h <= 1:
        return max(6, int(round(ink_height / 0.72)))
    return max(6, int(round(ref * ink_height / h)))


def mask_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """IoU of two ink masks after resizing ``b`` to ``a``'s ink box."""
    a = crop_to_ink(a)
    b = crop_to_ink(b)
    if a.shape[0] < 2 or a.shape[1] < 2 or b.shape[0] < 2 or b.shape[1] < 2:
        return 0.0
    b2 = cv2.resize(b, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_AREA) >= 128
    a2 = a >= 128
    # Tolerate 1px misregistration from antialiasing.
    k = np.ones((3, 3), np.uint8)
    a_d = cv2.dilate(a2.astype(np.uint8), k) > 0
    b_d = cv2.dilate(b2.astype(np.uint8), k) > 0
    inter = (a2 & b_d).sum() + (b2 & a_d).sum()
    total = a2.sum() + b2.sum()
    if total == 0:
        return 0.0
    precision_recall = inter / total
    # Penalise aspect ratio mismatch (glyph widths differ between families).
    ra = a.shape[1] / a.shape[0]
    rb = b.shape[1] / b.shape[0]
    aspect = min(ra, rb) / max(ra, rb)
    return float(precision_recall * (0.5 + 0.5 * aspect))


class FontMatcher:
    """Pick the library font whose rendering of the *known* text best matches the ink mask."""

    def __init__(self, library: FontLibrary):
        self.library = library

    def match(self, text: str | None, ink_mask: np.ndarray, ink_height: float) -> FontMatch | None:
        if not self.library.candidates:
            return None
        if not text or not text.strip() or ink_mask is None or ink_mask.sum() == 0:
            font = self.library.default()
            if font is None:
                return None
            return FontMatch(font, 0.0, max(6, int(round(ink_height / 0.72))))
        best: FontMatch | None = None
        target = crop_to_ink(ink_mask)
        for cand in self.library.candidates:
            try:
                size = size_for_ink_height(text, cand.path, ink_height)
                rendered = render_text_mask(text, cand.path, size)
            except OSError:
                continue
            score = mask_similarity(target, rendered)
            if best is None or score > best.score:
                best = FontMatch(cand, score, size)
        return best
