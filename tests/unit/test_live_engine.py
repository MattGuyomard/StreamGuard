import time

import numpy as np

from streamguard.core.geometry import Rect
from streamguard.live.engine import LiveEngine

BOX = Rect(40, 30, 60, 16)


class _Src:
    """Synthetic live source: a bright 'name' box appears from frame 10 on."""

    def __init__(self, n=60):
        self.i, self.n, self.ended = 0, n, False

    def read(self):
        if self.i >= self.n:
            self.ended = True
            return None
        img = np.full((120, 200, 3), 50, np.uint8)
        img[0, 0] = self.i % 256
        if self.i >= 10:
            img[BOX.to_slices()] = 255
        self.i += 1
        return img

    def close(self):
        pass


class _Sink:
    def __init__(self):
        self.frames = []

    def write(self, f):
        self.frames.append(f)

    def close(self):
        pass


def _detect_slow(frame):
    time.sleep(0.05)  # analysis much slower than capture
    return [BOX] if int(frame.image[BOX.y + 2, BOX.x + 2, 0]) == 255 else []


def test_no_frame_shows_the_name_even_with_slow_analysis():
    sink = _Sink()
    eng = LiveEngine(_detect_slow, _Src(), sink, capture_fps=100, delay_s=0.3, max_gap_s=0.3)
    st = eng.run(duration_s=5)
    assert st.emitted == len(sink.frames) > 0
    assert [f.frame_id for f in sink.frames] == sorted(f.frame_id for f in sink.frames)
    for f in sink.frames:
        assert int(f.image[BOX.y + 2, BOX.x + 2, 0]) != 255  # masked or slate, never raw
    assert st.analysed >= 3


def test_analysis_failure_blanks_and_stops():
    def boom(frame):
        raise RuntimeError("model crashed")

    sink = _Sink()
    eng = LiveEngine(boom, _Src(200), sink, capture_fps=100, delay_s=0.2)
    t = time.perf_counter()
    st = eng.run(duration_s=5)
    assert time.perf_counter() - t < 3
    assert st.errors and all(int(f.image[BOX.y + 2, BOX.x + 2, 0]) != 255 for f in sink.frames)


def test_stop_is_immediate():
    sink = _Sink()
    eng = LiveEngine(_detect_slow, _Src(10_000), sink, capture_fps=60, delay_s=0.5)
    import threading

    threading.Timer(0.5, eng.stop).start()
    t = time.perf_counter()
    eng.run(duration_s=30)
    assert time.perf_counter() - t < 2.5
