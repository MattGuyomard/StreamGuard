"""Image import/export (Unicode-safe paths on Windows)."""

from __future__ import annotations

import os
from pathlib import Path

import cv2
import numpy as np

from streamguard.core.errors import ImageLoadError

SUPPORTED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff")
MAX_SIDE = 8192


def load_image(path: str | os.PathLike[str]) -> np.ndarray:
    p = Path(path)
    if p.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ImageLoadError(f"unsupported image type '{p.suffix}'")
    try:
        data = np.fromfile(str(p), dtype=np.uint8)
    except OSError as exc:
        raise ImageLoadError(f"cannot read file: {exc.__class__.__name__}") from exc
    img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ImageLoadError("file is not a decodable image")
    if img.dtype != np.uint8:
        img = cv2.normalize(img, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    elif img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    if max(img.shape[:2]) > MAX_SIDE:
        raise ImageLoadError(f"image larger than {MAX_SIDE}px is not supported yet")
    return np.ascontiguousarray(img)


def save_image(path: str | os.PathLike[str], image_bgr: np.ndarray) -> None:
    p = Path(path)
    ext = p.suffix.lower() or ".png"
    if ext not in SUPPORTED_EXTENSIONS:
        raise ImageLoadError(f"unsupported export type '{ext}'")
    ok, buf = cv2.imencode(ext, image_bgr)
    if not ok:
        raise ImageLoadError("image encoding failed")
    p.parent.mkdir(parents=True, exist_ok=True)
    buf.tofile(str(p))
