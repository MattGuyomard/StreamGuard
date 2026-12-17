"""Deterministic synthetic fixtures: fictitious names drawn on known backgrounds.

Every sample keeps its clean background and per-text ground truth so the engine can be
measured (removal, style estimation, leak checks) without any real game or real player.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw

from streamguard.core.geometry import Rect
from streamguard.style.fonts import FontCandidate, FontLibrary, load_font

# Fictitious, generated-looking names. None of them is meant to identify a real person.
FICTITIOUS_NAMES = (
    "DarkShadow92", "NightWolf", "xX_Pyro_Xx", "Kettle77", "LunaFox", "ZeroGrav",
    "Mossback", "Quill_Rider", "Brickfall", "Vexa404", "Orbitron5", "TacoNinja",
)

BACKGROUNDS = ("solid", "gradient", "texture", "panel")


@dataclass(slots=True)
class GroundTruthText:
    text: str
    rect: Rect  # ink bounding box incl. outline/shadow, image coordinates
    fill: tuple[int, int, int]  # RGB
    outline: tuple[int, int, int] | None
    outline_width: int
    shadow: tuple[int, int, int] | None
    shadow_offset: tuple[int, int]
    font: FontCandidate
    font_size: int
    ink_height: int  # fill-only ink height in px


@dataclass(slots=True)
class SyntheticSample:
    name: str
    image_bgr: np.ndarray
    clean_bgr: np.ndarray
    background: str
    texts: list[GroundTruthText] = field(default_factory=list)


def make_background(kind: str, size: tuple[int, int], rng: np.random.Generator) -> np.ndarray:
    w, h = size
    if kind == "solid":
        c = rng.integers(10, 90, 3)
        return np.full((h, w, 3), c, np.uint8)
    if kind == "gradient":
        c0 = rng.integers(0, 80, 3).astype(np.float32)
        c1 = rng.integers(60, 160, 3).astype(np.float32)
        t = np.linspace(0, 1, w, dtype=np.float32)[None, :, None]
        g = c0 * (1 - t) + c1 * t
        return np.repeat(g, h, axis=0).clip(0, 255).astype(np.uint8)
    if kind in ("texture", "panel"):
        base = rng.integers(30, 120, 3).astype(np.float32)
        noise = rng.normal(0, 1, (h // 8 + 1, w // 8 + 1, 3)).astype(np.float32)
        import cv2

        noise = cv2.resize(noise, (w, h), interpolation=cv2.INTER_CUBIC)
        fine = rng.normal(0, 6, (h, w, 3)).astype(np.float32)
        img = base + 28 * noise + fine
        if kind == "panel":
            img[h // 6 : h - h // 6, :] = img[h // 6 : h - h // 6, :] * 0.35 + 10
        return img.clip(0, 255).astype(np.uint8)
    raise ValueError(f"unknown background kind: {kind}")


def draw_text(
    rgb: Image.Image,
    xy: tuple[int, int],
    text: str,
    font: FontCandidate,
    size: int,
    fill: tuple[int, int, int],
    outline: tuple[int, int, int] | None = None,
    outline_width: int = 0,
    shadow: tuple[int, int, int] | None = None,
    shadow_offset: tuple[int, int] = (0, 0),
) -> tuple[Rect, int]:
    """Draw like a game HUD would. Returns (ink rect incl. effects, fill ink height)."""
    f = load_font(font.path, size)
    d = ImageDraw.Draw(rgb)
    x, y = xy
    if shadow is not None:
        d.text((x + shadow_offset[0], y + shadow_offset[1]), text, font=f, fill=shadow)
    if outline is not None and outline_width > 0:
        d.text((x, y), text, font=f, fill=fill, stroke_width=outline_width, stroke_fill=outline)
    else:
        d.text((x, y), text, font=f, fill=fill)
    l, t, r, b = d.textbbox((x, y), text, font=f, stroke_width=outline_width if outline else 0)
    fl, ft, fr, fb = d.textbbox((x, y), text, font=f)
    rect = Rect(l, t, r - l, b - t)
    if shadow is not None:
        rect = rect.union(Rect(l + shadow_offset[0], t + shadow_offset[1], r - l, b - t))
    return rect, fb - ft


def generate_sample(
    seed: int,
    library: FontLibrary,
    background: str | None = None,
    size: tuple[int, int] = (640, 240),
    n_texts: int = 2,
) -> SyntheticSample:
    rng = np.random.default_rng(seed)
    bg_kind = background or BACKGROUNDS[seed % len(BACKGROUNDS)]
    clean = make_background(bg_kind, size, rng)
    img = Image.fromarray(clean[:, :, ::-1].copy())
    fonts = [c for c in library.candidates if c.name not in ("Georgia",)]
    if not fonts:
        raise RuntimeError("no font available for synthetic fixtures")
    texts: list[GroundTruthText] = []
    row_h = size[1] // max(1, n_texts)
    for i in range(n_texts):
        name = FICTITIOUS_NAMES[(seed * 7 + i * 5) % len(FICTITIOUS_NAMES)]
        font = fonts[(seed + i * 3) % len(fonts)]
        font_size = int(rng.integers(22, 44))
        fill = tuple(int(v) for v in rng.integers(170, 256, 3))
        style = (seed + i) % 3  # 0 plain, 1 outline, 2 shadow
        outline = (0, 0, 0) if style == 1 else None
        ow = max(1, font_size // 14) if style == 1 else 0
        shadow = (0, 0, 0) if style == 2 else None
        so = (2, 2) if style == 2 else (0, 0)
        x = int(rng.integers(16, 60))
        y = i * row_h + max(4, (row_h - font_size) // 2)
        rect, ink_h = draw_text(img, (x, y), name, font, font_size, fill, outline, ow, shadow, so)
        texts.append(GroundTruthText(name, rect, fill, outline, ow, shadow, so, font, font_size, ink_h))
    out = np.asarray(img)[:, :, ::-1].copy()
    return SyntheticSample(f"synthetic_{seed:03d}_{bg_kind}", out, clean, bg_kind, texts)
