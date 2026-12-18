import threading
import time

import numpy as np
import pytest

from streamguard.core.errors import OcrUnavailableError
from streamguard.core.geometry import Rect
from streamguard.core.types import TextRegion
from streamguard.live.coverage import Analysis, State, compose, decide
from streamguard.live.engine import LiveEngine
from streamguard.pipeline.static_pipeline import RegionReport, RegionRequest, StaticImagePipeline
from streamguard.privacy.failsafe import OPAQUE_BGR, RegionStatus
from streamguard.video.frames import Frame


def frame(i, ms, img=None):
    return Frame.make(i, ms, np.zeros((60, 120, 3), np.uint8) if img is None else img)


def test_verification_error_masks_entire_zone():
    class Broken:
        def detect(self, image):
            raise OcrUnavailableError("test")
    r = Rect(5, 6, 48, 12)
    region = TextRegion.manual(r)
    region.text = "Example"
    rep = RegionReport(region.id, RegionStatus.REPLACED, "alias", zone=r)
    out = StaticImagePipeline(ocr=Broken())._verify_batch(frame(0, 0).image.copy(),
                                                         [RegionRequest(region, "alias")], [rep])
    assert rep.verification == "unavailable"
    assert rep.status == RegionStatus.OPAQUE_FALLBACK
    assert (out[r.to_slices()] == OPAQUE_BGR).all()


@pytest.mark.parametrize("left,right", [(0, 2800), (-600, 700)])
def test_both_distances_required(left, right):
    assert decide(frame(1, 500), (Analysis(frame(0, left), ()), Analysis(frame(2, right), ())), 1).state == State.BLOCKED


def test_transient_equal_luminance_and_atomic_empty():
    a, b = Analysis(frame(0, 0), ()), Analysis(frame(2, 200), ())
    img = a.frame.image.copy()
    img[20:23, 40:52, 0] = 40  # colour-only change above the compression tolerance (v0.8.3)
    f = frame(1, 100, img)
    assert decide(f, (a,), 1).state == State.BLOCKED
    state, out = compose(f, decide(f, (a, b), 1), "hud")
    assert state == State.MASKED and (out[20:23, 40:52] == OPAQUE_BGR).all()
    assert not out[5, 5].any()
    assert decide(a.frame, (a,), 1).state == State.CLEAR
    noise = a.frame.image.copy()
    noise[20:23, 40:52, 0] = 4  # below the tolerance: compression noise, not a label
    quiet = frame(1, 100, noise)
    assert compose(quiet, decide(quiet, (a, b), 1), "hud")[0] == State.CLEAR


def test_stop_preempts_backlog_and_slow_worker():
    gate = threading.Event()
    started = threading.Event()

    class Source:
        def read(self):
            return frame(0, 0).image
        def close(self):
            pass

    class Sink:
        neutral = False
        def write(self, f):
            pytest.fail("no draining allowed")
        def neutralize(self):
            self.neutral = True
        def close(self):
            pass

    def slow(f):
        started.set()
        gate.wait(3)
        return []

    sink = Sink()
    engine = LiveEngine(slow, Source(), sink, capture_fps=100, delay_s=2, max_bytes=43200)
    thread = threading.Thread(target=engine.run)
    thread.start()
    try:
        assert started.wait(1)
        time.sleep(.1)
        engine.stop()
        thread.join(.6)
        assert not thread.is_alive() and sink.neutral
        assert engine.stats.dropped_queue_full and engine.stats.peak_queue_bytes <= 43200
        assert not engine._queue
    finally:
        gate.set()


def test_history_window():
    stats = LiveEngine(None, None, None).stats
    stats.output_delay_ms.extend(range(250000))
    assert len(stats.output_delay_ms) == 4096
    assert stats.summary()["output_delay_ms_p50_p95_p99"][0] > 240000


def test_invalid_box_and_reused_id_are_blocked():
    a = frame(0, 0)
    assert decide(a, (Analysis(a, (Rect(-4, 4, 20, 10),)),), 1).state == State.BLOCKED
    assert decide(frame(0, 0), (Analysis(a, ()),), 1).state == State.BLOCKED


def test_repeated_video_does_not_accumulate():
    from streamguard.core.types import OcrResult
    from streamguard.video.frames import ListSource
    from streamguard.video.protector import VideoProtector, VideoPolicy

    class Empty:
        def detect(self, img):
            return OcrResult("test", (120, 60))

    class Discard:
        def write(self, f):
            pass
        def close(self):
            pass

    prot = VideoProtector(StaticImagePipeline(ocr=Empty()), VideoPolicy(lookahead_frames=5))
    report = prot.process(ListSource([frame(0, 0).image] * 5000), Discard())
    assert report.frames_out == 5000 and report.duplicates == 4999
    assert report.max_buffered <= 9 and len(report.frames) == 4096
    assert sum(report.states.values()) == 5000


def test_persistent_empty_ocr_refinement_preserves_initial_evidence():
    from streamguard.core.types import OcrResult
    from streamguard.video.protector import VideoProtector

    class Empty:
        def detect(self, img):
            return OcrResult("test", (img.shape[1], img.shape[0]))

    prot = VideoProtector(StaticImagePipeline(ocr=Empty()))
    words = [(f"Example{i}", Rect(50, 50+i*12, 45, 10)) for i in range(3)]
    assert prot._refine_small(np.zeros((400, 800, 3), np.uint8), words, []) == words


def test_blocking_sink_can_be_interrupted():
    entered, closed = threading.Event(), threading.Event()

    class Source:
        def read(self):
            return frame(0, 0).image
        def close(self):
            pass

    class Sink:
        def write(self, f):
            entered.set()
            closed.wait(2)
        def neutralize(self):
            closed.set()
        def close(self):
            pass

    engine = LiveEngine(lambda f: [], Source(), Sink(), delay_s=.03)
    t = threading.Thread(target=engine.run)
    t.start()
    assert entered.wait(1)
    start = time.monotonic()
    engine.stop()
    assert time.monotonic() - start < .3
    t.join(1)
    assert not t.is_alive() and closed.is_set()


def test_vram_pressure_stops_output(monkeypatch):
    from streamguard.live import engine as module
    monkeypatch.setattr(module, "process_vram_bytes", lambda: 1025)
    neutral = threading.Event()

    class Source:
        def read(self):
            return None
        def close(self):
            pass

    class Sink:
        def neutralize(self):
            neutral.set()
        def close(self):
            pass

    engine = LiveEngine(lambda f: [], Source(), Sink(), vram_bytes=1024)
    st = engine.run(.5)
    assert neutral.is_set() and st.errors and st.peak_vram_bytes == 1025


def test_mixed_provider_rejected(monkeypatch):
    from types import SimpleNamespace
    import rapidocr
    from streamguard.ocr.rapidocr_backend import RapidOcrBackend

    class Engine:
        def __init__(self, params):
            assert params["EngineConfig.onnxruntime.use_dml"]
            for k in ("det", "rec", "cls"):
                ep = "CPUExecutionProvider" if k == "rec" else "DmlExecutionProvider"
                session = SimpleNamespace(get_providers=lambda ep=ep: [ep])
                setattr(self, "text_" + k, SimpleNamespace(session=SimpleNamespace(session=session)))

        def __call__(self, sample):
            pass

    monkeypatch.setattr(rapidocr, "RapidOCR", Engine)
    backend = RapidOcrBackend(provider="DmlExecutionProvider")
    with pytest.raises(OcrUnavailableError):
        backend.warmup()
    assert backend._engine is None


def test_wrong_profile_resolution_rejected():
    from streamguard.live.analyzer import LiveAnalyzer
    from streamguard.video.protector import VideoProtector

    class Empty:
        def recognize_lines(self, crops):
            return [("", 0)] * len(crops)

    run = LiveAnalyzer(VideoProtector(StaticImagePipeline(ocr=Empty())), (Rect(4, 4, 30, 12),))
    original = frame(0, 0)
    result = run(original)
    state, out = compose(original, decide(original, (result,), 1), "hud")
    assert state == State.MASKED and (out[4:16, 4:34] == OPAQUE_BGR).all()
    with pytest.raises(ValueError):
        run(frame(1, 50, np.zeros((80, 120, 3), np.uint8)))
