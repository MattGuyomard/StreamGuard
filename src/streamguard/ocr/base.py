"""Replaceable OCR interface."""

from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np

from streamguard.core.types import OcrResult


class OcrBackend(ABC):
    name: str = "abstract"

    @abstractmethod
    def warmup(self) -> None:
        """Load models. Raises OcrUnavailableError if the backend cannot run."""

    @abstractmethod
    def detect(self, image_bgr: np.ndarray) -> OcrResult:
        """Detect and read text. Raises OcrUnavailableError on backend failure."""
