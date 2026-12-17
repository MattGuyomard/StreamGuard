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


def test_video_lab_end_to_end(tmp_path, font_library):
    """Video Lab: load mp4 -> protect to a new file -> step frames -> OCR leak audit."""
    from PySide6.QtWidgets import QApplication

    from streamguard.app import theme
    from streamguard.app.main import MainWindow
    from streamguard.testing.synthetic_video import generate_video
    from streamguard.video.frames import ListSource, VideoFileSink

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(theme.QSS)
    vid = generate_video(font_library, n_frames=16, cut=10, appear=3, disappear=13)
    src = tmp_path / "clip.mp4"
    h, w = vid.frames[0].shape[:2]
    sink = VideoFileSink(src, vid.fps, (w, h))
    for f in ListSource(vid.frames, vid.fps).frames():
        sink.write(f)
    sink.close()

    win = MainWindow()
    win.resize(1400, 860)
    win.show()
    win.pages.setCurrentIndex(1)
    page = win.video_lab
    page.load_path(str(src))
    assert page._src_path == str(src)  # noqa: SLF001
    from streamguard.core.geometry import Rect

    page.btn_zone.setChecked(True)
    assert page.view_src.manual_mode
    page._on_zone_drawn(Rect(10, 10, 160, 50))  # noqa: SLF001 - same path as a drag on the original
    assert not page.btn_zone.isChecked() and len(page._zones) == 1  # noqa: SLF001
    assert "1 zone" in page.zone_label.text()
    page.names.setText(", ".join(vid.names))
    out = tmp_path / "clip_protected.mp4"
    page.run(str(out))
    _wait(app, page, timeout=180)
    rep = page._report  # noqa: SLF001
    assert rep is not None and not rep.cancelled
    assert rep.frames_out == rep.frames_in == 16
    assert out.is_file() and out.stat().st_size > 0
    page.slider.setValue(5)
    app.processEvents()
    assert "image 5" in page.frame_label.text()
    page.audit()
    _wait(app, page, timeout=180)
    assert page._audit is not None and page._audit.frames_checked == 16  # noqa: SLF001
    assert page._audit.leaked_frames == []  # noqa: SLF001
    shot = os.environ.get("STREAMGUARD_SCREENSHOT_VIDEO")
    if shot:
        win.grab().save(shot)
    win.close()
