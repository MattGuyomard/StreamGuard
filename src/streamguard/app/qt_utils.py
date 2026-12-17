from __future__ import annotations

import logging
from typing import Any, Callable

import numpy as np
from PySide6.QtCore import QObject, QRunnable, Signal
from PySide6.QtGui import QImage, QPixmap


def bgr_to_pixmap(image: np.ndarray) -> QPixmap:
    img = np.ascontiguousarray(image)
    h, w = img.shape[:2]
    qimg = QImage(img.data, w, h, img.strides[0], QImage.Format.Format_BGR888)
    return QPixmap.fromImage(qimg.copy())


class _Signals(QObject):
    finished = Signal(object)
    failed = Signal(str, str)  # exception class name, short message (no OCR text)


class Task(QRunnable):
    """Run ``fn`` off the GUI thread and report through Qt signals."""

    def __init__(self, fn: Callable[..., Any], *args: Any):
        super().__init__()
        self.fn, self.args = fn, args
        self.signals = _Signals()

    def run(self) -> None:  # pragma: no cover - exercised through the GUI
        try:
            res = self.fn(*self.args)
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).error("background task failed: %s", exc.__class__.__name__)
            self.signals.failed.emit(exc.__class__.__name__, str(exc)[:200])
        else:
            self.signals.finished.emit(res)
