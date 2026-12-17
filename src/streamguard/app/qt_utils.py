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
    progress = Signal(int, int)


class Task(QRunnable):
    """Run ``fn`` off the GUI thread and report through Qt signals.

    With ``with_progress=True`` the function receives a ``progress(done, total)`` callable
    as its last argument (emitted as a queued Qt signal)."""

    def __init__(self, fn: Callable[..., Any], *args: Any, with_progress: bool = False):
        super().__init__()
        self.signals = _Signals()
        self.fn = fn
        self.args = args + ((lambda d, t: self.signals.progress.emit(int(d), int(t))),) if with_progress else args

    def run(self) -> None:  # pragma: no cover - exercised through the GUI
        try:
            res = self.fn(*self.args)
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).error("background task failed: %s", exc.__class__.__name__, exc_info=True)
            self.signals.failed.emit(exc.__class__.__name__, str(exc)[:200])
        else:
            self.signals.finished.emit(res)
