from __future__ import annotations

import os

import numpy as np
import pytest

from streamguard.style.fonts import FontLibrary


@pytest.fixture(scope="session")
def font_library() -> FontLibrary:
    lib = FontLibrary.discover(["assets/fonts"], use_system_fonts=True)
    if not lib.candidates:
        pytest.skip("no local font available")
    return lib


@pytest.fixture(scope="session")
def ocr_backend():
    from streamguard.ocr.rapidocr_backend import RapidOcrBackend
    from streamguard.core.errors import OcrUnavailableError

    backend = RapidOcrBackend()
    try:
        backend.warmup()
    except OcrUnavailableError as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"OCR backend unavailable: {exc}")
    return backend


def color_distance(a, b) -> float:
    return float(np.linalg.norm(np.asarray(a, float) - np.asarray(b, float)))


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
