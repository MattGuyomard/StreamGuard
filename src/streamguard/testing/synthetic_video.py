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
