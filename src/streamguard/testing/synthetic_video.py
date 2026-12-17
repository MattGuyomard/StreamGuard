"""Deterministic synthetic videos with per-frame ground truth.

Scenario (default 48 frames, 480x270):
* a static outlined name (whole clip, scene A only);
* a name moving left -> right;
* a name that appears at ``appear`` and disappears at ``disappear`` (between keyframes);
* a hard scene cut at ``cut``: new background, names at new positions;
* the background texture scrolls every frame (camera motion).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image

from streamguard.core.geometry import Rect
from streamguard.style.fonts import FontLibrary
from streamguard.testing.synthetic import draw_text


@dataclass(slots=True)
class FrameTruth:
    texts: list[tuple[str, Rect]] = field(default_factory=list)


@dataclass(slots=True)
class SyntheticVideo:
    frames: list[np.ndarray]
    truth: list[FrameTruth]
    fps: float
    names: list[str]
    cut: int
    appear: int
    disappear: int


def _texture(seed: int, w: int, h: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    base = rng.integers(30, 110, 3).astype(np.float32)
    noise = rng.normal(0, 1, (h // 6 + 1, w // 6 + 1, 3)).astype(np.float32)
    noise = cv2.resize(noise, (w, h), interpolation=cv2.INTER_CUBIC)
    return np.clip(base + 26 * noise + rng.normal(0, 5, (h, w, 3)), 0, 255).astype(np.uint8)


def generate_video(fonts: FontLibrary, n_frames: int = 48, size: tuple[int, int] = (480, 270),
                   cut: int = 30, appear: int = 9, disappear: int = 19, fps: float = 30.0,
                   seed: int = 3) -> SyntheticVideo:
    w, h = size
    bg_a = _texture(seed, w + n_frames * 3, h)
    bg_b = _texture(seed + 1, w + n_frames * 3, h)
    bold = fonts.default_bold() or fonts.default()
    regular = fonts.default()
    names = ["NightWolf", "Vexa404", "Kettle77"]
    frames, truth = [], []
    for i in range(n_frames):
        scene_b = i >= cut
        bg = (bg_b if scene_b else bg_a)[:, i * 3 : i * 3 + w].copy()
        if scene_b:  # darker HUD panel on scene B
            bg[h - 70 :, :] = (bg[h - 70 :, :] * 0.4).astype(np.uint8)
        img = Image.fromarray(bg[:, :, ::-1].copy())
        ft = FrameTruth()
        if not scene_b:
            r, _ = draw_text(img, (20, 18), names[0], bold, 26, (255, 255, 255), outline=(0, 0, 0), outline_width=2)
            ft.texts.append((names[0], r))
            x = 30 + i * 5
            r, _ = draw_text(img, (x, 120), names[1], regular, 28, (255, 214, 64), shadow=(0, 0, 0), shadow_offset=(2, 2))
            ft.texts.append((names[1], r))
            if appear <= i < disappear:
                r, _ = draw_text(img, (260, 200), names[2], bold, 24, (120, 230, 255))
                ft.texts.append((names[2], r))
        else:
            r, _ = draw_text(img, (24, h - 55), names[0], regular, 26, (255, 255, 255))
            ft.texts.append((names[0], r))
            x = 300 - (i - cut) * 4
            r, _ = draw_text(img, (x, 60), names[1], bold, 30, (255, 120, 120), outline=(20, 0, 0), outline_width=2)
            ft.texts.append((names[1], r))
        frames.append(np.asarray(img)[:, :, ::-1].copy())
        truth.append(ft)
    return SyntheticVideo(frames, truth, fps, names, cut, appear, disappear)


@dataclass(slots=True)
class SyntheticScoreboard:
    frames: list[np.ndarray]
    names: list[str]  # fictitious, NOT declared to the protector in tests
    numbers: list[str]
    name_zone: tuple[float, float, float, float]  # relative rect of the name column
    name_rects: list[Rect]
    fps: float


def generate_scoreboard(fonts: FontLibrary, n_frames: int = 12, size: tuple[int, int] = (640, 360),
                        seed: int = 5) -> SyntheticScoreboard:
    """Scoreboard panel (names + game quantities) over a scrolling textured scene.

    Mimics the HUD of the real clip used for validation without copying any real name:
    names without digits or camel case (which the rules alone cannot recognise).
    """
    w, h = size
    bg = _texture(seed, w + n_frames * 3, h)
    font = fonts.default()
    names = ["Moonfern", "Talia", "Orrin", "Bramblewick"]
    numbers = ["475", "46.8No", "307,167", "9.35T"]
    x0, y0, row = w - 230, 40, 34
    frames, name_rects = [], []
    for i in range(n_frames):
        img_bgr = bg[:, i * 3 : i * 3 + w].copy()
        img_bgr[y0 - 10 : y0 + row * len(names), x0 - 10 :] = (img_bgr[y0 - 10 : y0 + row * len(names), x0 - 10 :] * 0.35).astype(np.uint8)
        img = Image.fromarray(img_bgr[:, :, ::-1].copy())
        rects = []
        for k, (n, v) in enumerate(zip(names, numbers)):
            r, _ = draw_text(img, (x0, y0 + k * row), n, font, 20, (235, 235, 235))
            rects.append(r)
            draw_text(img, (x0 + 140, y0 + k * row), v, font, 20, (235, 235, 235))
        frames.append(np.asarray(img)[:, :, ::-1].copy())
        name_rects = rects
    zone = ((x0 - 6) / w, (y0 - 6) / h, 130 / w, (row * len(names) + 6) / h)
    return SyntheticScoreboard(frames, names, numbers, zone, name_rects, 30.0)
