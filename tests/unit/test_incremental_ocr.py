import cv2
import numpy as np

from streamguard.core.geometry import Rect
from streamguard.core.types import OcrResult, RegionLevel, RegionSource, TextRegion
from streamguard.ocr.incremental import IncrementalReader


def _frame(texts, shift=(0, 0)):
    rng = np.random.default_rng(3)
    img = (rng.random((240, 400, 3)) * 40 + 60).astype(np.uint8)  # textured background
    for t, (x, y) in texts:
        cv2.putText(img, t, (x + shift[0], y + shift[1]), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    return img


class _Stub:
    """Detection = bright-text boxes; recognition = which known text is drawn there (by box)."""

    def __init__(self, layout):
        self.layout = layout  # text -> (x, y) baseline origin, in the current frame
        self.rec_calls = 0

    def _boxes(self, img):
        m = (cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) > 200).astype(np.uint8)
        m = cv2.dilate(m, np.ones((5, 9), np.uint8))
        n, _, st, _ = cv2.connectedComponentsWithStats(m)
        return [Rect(int(x), int(y), int(w), int(h)) for x, y, w, h, a in st[1:] if a > 30]

    def detect_boxes(self, img):
        return self._boxes(img)

    def detect(self, img):
        self.rec_calls += 1
        out = OcrResult("stub", (img.shape[1], img.shape[0]))
        for b in self._boxes(img):
            out.words.append(TextRegion("w", b.as_polygon(), "?", 1.0, RegionSource.OCR, RegionLevel.WORD))
        return out


def _reader(stub, words_of):
    def full(img):
        return words_of(img)

    return IncrementalReader(stub, full, refresh_every=100)


def test_unchanged_lines_are_reused_and_follow_a_camera_shift():
    texts = [("Alpha", (30, 60)), ("Bravo42", (200, 150))]
    stub = _Stub(texts)
    named = lambda img: [(t, b) for (t, _), b in zip(texts, sorted(stub._boxes(img), key=lambda r: r.y))]  # noqa: E731
    r = _reader(stub, named)
    first = r.read(_frame(texts))
    assert r.stats.full_reads == 1
    moved = r.read(_frame(texts, shift=(6, -4)))
    assert stub.rec_calls == 0  # nothing recognised again
    assert sorted(t for t, _ in moved) == sorted(t for t, _ in first)
    a0 = dict(first)["Alpha"]
    a1 = dict(moved)["Alpha"]
    assert abs((a1.x - a0.x) - 6) <= 1 and abs((a1.y - a0.y) + 4) <= 1


def test_changed_or_new_text_is_always_recognised():
    texts = [("Alpha", (30, 60)), ("Bravo42", (200, 150))]
    stub = _Stub(texts)
    named = lambda img: [(t, b) for (t, _), b in zip(texts, sorted(stub._boxes(img), key=lambda r: r.y))]  # noqa: E731
    r = _reader(stub, named)
    r.read(_frame(texts))
    out = r.read(_frame([("Alpha", (30, 60)), ("Zulu77", (200, 150)), ("Newcomer", (40, 210))]))
    assert stub.rec_calls >= 1
    assert r.stats.reused_boxes == 1  # only "Alpha" was unchanged
    assert sum(t == "?" for t, _ in out) >= 2  # the changed and the new line were re-read
