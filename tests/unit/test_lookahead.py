"""Look-ahead buffer: a name the OCR reads only from frame 9 on must be hidden on the earlier
buffered frames too (the OCR is a stub, so the test isolates the buffering logic)."""

import cv2
import numpy as np

from streamguard.config import AppConfig
from streamguard.core.geometry import Rect
from streamguard.core.types import OcrResult, RegionLevel, RegionSource, TextRegion
from streamguard.pipeline.static_pipeline import StaticImagePipeline
from streamguard.style.fonts import FontLibrary
from streamguard.video.frames import ListSink, ListSource
from streamguard.video.protector import VideoPolicy, VideoProtector

NAME_BOX = Rect(120, 80, 150, 30)


def _frames(n=16):
    rng = np.random.default_rng(1)
    base = (rng.random((240, 400, 3)) * 30 + 40).astype(np.uint8)
    cv2.putText(base, "Qx7Name", (NAME_BOX.x + 4, NAME_BOX.y2 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (240, 240, 240), 2)
    out = []
    for i in range(n):
        f = base.copy()
        f[0, 0] = (i * 12, i * 12, i * 12)  # frame index marker (not a duplicate), read by the stub OCR only
        out.append(f)
    return out


class _LateOcr:
    """Reads the name only on full frames from frame 9 on (blurred/rotating before)."""

    name = "stub"

    def detect(self, img):
        out = OcrResult("stub", (img.shape[1], img.shape[0]))
        if img.shape[:2] == (240, 400) and int(img[0, 0, 0]) // 12 >= 9:
            out.words.append(TextRegion("w", NAME_BOX.as_polygon(), "Qx7Name", 0.99, RegionSource.OCR, RegionLevel.WORD))
        return out

    def warmup(self):
        pass


def _run(lookahead):
    pipe = StaticImagePipeline(AppConfig(), ocr=_LateOcr(), fonts=FontLibrary.discover([], True))
    pol = VideoPolicy(known_names=["Qx7Name"], lookahead_frames=lookahead, incremental_ocr=False,
                      refine_small_text=False)
    prot = VideoProtector(pipe, pol, keyframe_interval=4, motion_threshold=1e9, use_sprites=False)
    src = _frames()
    sink = ListSink()
    rep = prot.process(ListSource(src, 30.0), sink)
    changed = [bool(np.any(o.image[NAME_BOX.to_slices()] != s[NAME_BOX.to_slices()])) for o, s in zip(sink.frames, src)]
    return changed, rep


def test_without_lookahead_the_first_frames_show_the_name():
    changed, _ = _run(0)
    assert not all(changed[:8])


def test_lookahead_hides_the_name_before_its_first_reading():
    changed, rep = _run(30)
    assert all(changed), changed
    assert rep.frames_out == 16 and rep.max_buffered <= 4 + 2 + 30
