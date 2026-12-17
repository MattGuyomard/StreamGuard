"""GUI smoke test (offscreen Qt): import -> OCR -> select -> protect, through the real widgets."""

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

pytestmark = [pytest.mark.gui, pytest.mark.ocr]


def _wait(app, page, timeout=60):
    from PySide6.QtCore import QThreadPool

    end = time.time() + timeout
    while time.time() < end:
        QThreadPool.globalInstance().waitForDone(50)
        app.processEvents()
        if not page._busy:  # noqa: SLF001
            return
    raise TimeoutError


def test_test_lab_end_to_end(tmp_path, font_library):
    from PySide6.QtWidgets import QApplication

    from streamguard.app import theme
    from streamguard.app.main import MainWindow
    from streamguard.io.images import load_image, save_image
    from streamguard.pipeline.static_pipeline import text_matches
    from streamguard.privacy.failsafe import OutputState
    from streamguard.testing.synthetic import generate_sample

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(theme.QSS)
    sample = generate_sample(0, font_library, background="solid")
    src = tmp_path / "sample.png"
    save_image(src, sample.image_bgr)

    win = MainWindow()
    win.resize(1400, 860)
    win.show()
    page = win.test_lab
    page.load_path(str(src))
    _wait(app, page)
    assert page._analysis is not None and page._regions  # noqa: SLF001
    target = next(r for r in page._regions.values() if text_matches(r.text, sample.texts[0].text))  # noqa: SLF001
    page._on_canvas_toggle(target.id, True)  # noqa: SLF001 - same path as a click on the box
    assert page.btn_protect.isEnabled()
    page.protect()
    _wait(app, page)
    assert page._result is not None  # noqa: SLF001
    assert page._result.state in (OutputState.PROTECTED, OutputState.DEGRADED)  # noqa: SLF001
    out = tmp_path / "protected.png"
    save_image(out, page._result.image)  # noqa: SLF001 - export() uses a file dialog
    assert load_image(out).shape == sample.image_bgr.shape
    shot = os.environ.get("STREAMGUARD_SCREENSHOT")
    if shot:
        win.grab().save(shot)
    win.close()
