import threading
from types import SimpleNamespace
import time

import numpy as np

from streamguard.core.errors import OcrUnavailableError
from streamguard.core.geometry import Rect
from streamguard.live.coverage import Analysis, RegionState as R, State, compose, decide
from streamguard.live.engine import LiveEngine
from streamguard.live.progressive import ProgressiveAnalyzer
from streamguard.ocr.presence import PresenceDetector, change_rois
from streamguard.privacy.failsafe import OPAQUE_BGR
from streamguard.video.frames import Frame
from streamguard.pipeline.static_pipeline import StaticImagePipeline
from streamguard.video.protector import VideoProtector

BOX = Rect(10, 10, 70, 18)


def frame(i):
    return Frame.make(i, i*10, np.full((90, 150, 3), 150, np.uint8))


def make(ocr, boxes=(BOX,)):
    pipe = StaticImagePipeline(ocr=ocr)
    detector = SimpleNamespace(detect=lambda im, width: boxes)
    return ProgressiveAnalyzer(VideoProtector(pipe), detector=detector)


class Broken:
    device = "cpu"

    def recognize_lines(self, crops):
        raise OcrUnavailableError("injected")


def test_detection_before_recognition_and_failure():
    analyzer = make(Broken())
    job = analyzer(frame(0))
    assert job.states == (R.DETECTED,)
    updates = []
    analyzer.refine(job, lambda a: updates.append(a) is None)
    assert updates[0].states == (R.READING,)
    assert updates[-1].states == (R.UNCERTAIN,)
    for a in [job] + updates:
        state, out = compose(job.frame, decide(job.frame, (a,), .5), "hud")
        assert state == State.MASKED and (out[BOX.to_slices()] == OPAQUE_BGR).all()


def test_detector_silence_is_not_clear():
    result = make(Broken(), ())(frame(0))
    assert decide(result.frame, (result,), .5).state == State.BLOCKED


def test_atomic_update_cannot_restore_or_retarget():
    engine = LiveEngine(None, None, None, clock=lambda: .1)
    item = make(Broken())(frame(1))
    engine._analyses.append(item)
    assert not engine._upgrade(Analysis(frame(1), (BOX,), states=(R.READING,)))
    assert not engine._upgrade(Analysis(item.frame, ()))
    assert engine._upgrade(Analysis(item.frame, (BOX,), states=(R.READING,)))
    engine._taken_id = 1
    assert not engine._upgrade(item)


def test_late_recognition_leaves_masks_and_does_not_stall_detection():
    entered, release = threading.Event(), threading.Event()

    class Slow(Broken):
        def recognize_lines(self, crops):
            entered.set()
            release.wait(2)
            return [("123", .99)] * len(crops)

    class Source:
        def read(self):
            return frame(0).image
        def close(self):
            pass

    class Sink:
        images = []
        def write(self, f):
            self.images.append(f.image)
        def neutralize(self):
            pass
        def close(self):
            pass

    engine = LiveEngine(make(Slow()), Source(), Sink(), capture_fps=50, delay_s=.06)
    thread = threading.Thread(target=engine.run)
    thread.start()
    try:
        assert entered.wait(1)
        time.sleep(.25)
        assert engine.stats.analysed >= 4
        assert engine.sink.images
        assert all((img[BOX.to_slices()] == OPAQUE_BGR).all() for img in engine.sink.images)
    finally:
        engine.stop()
        release.set()
        thread.join(1)
    assert not thread.is_alive()


def test_non_sensitive_label_without_temporal_proof_stays_masked():
    ocr = SimpleNamespace(device="cpu", recognize_lines=lambda crops: [("123", .99)])
    analyzer = make(ocr)
    job = analyzer(frame(0))
    updates = []
    analyzer.refine(job, lambda a: updates.append(a) is None)
    result = updates[-1]
    assert result.states == (R.NON_SENSITIVE,) and result.rects == (BOX,) and not result.tiles


def test_verified_plate_upgrades_only_its_region():
    ocr = SimpleNamespace(device="cpu", recognize_lines=lambda crops: [("@Nova9", .99)])
    analyzer = make(ocr)
    tile = np.full((18, 70, 3), 45, np.uint8)
    tile.setflags(write=False)
    analyzer._compact = lambda r, text: tile
    job = analyzer(frame(0))
    updates = []
    analyzer.refine(job, lambda a: updates.append(a) is None)
    assert (R.SENSITIVE,) in [a.states for a in updates]
    result = updates[-1]
    assert result.states == (R.READY,)
    assert compose(job.frame, decide(job.frame, (result,), .1), "hud")[0] == State.REPLACED
    changed = job.frame.image.copy()
    changed[15:17, 26:29] = 90
    f = Frame.make(1, 10, changed)
    state, out = compose(f, decide(f, (result, analyzer(frame(2))), .1), "hud")
    assert state == State.MASKED and (out[BOX.to_slices()] == OPAQUE_BGR).all()


def test_tensor_matches_normalization_and_handles_strided_rois():
    detector = PresenceDetector.__new__(PresenceDetector)
    detector.buffer = None
    detector.lut = (np.arange(256, dtype=np.float32)[:, None, None] - np.array([3, 5, 7], np.float32))/255
    data = np.random.default_rng(42).integers(0, 256, (128, 97, 3), np.uint8)[:, ::2]
    expected = ((data.astype(np.float32) - np.array([3, 5, 7], np.float32))/255).transpose(2, 0, 1)
    assert np.array_equal(detector.tensor(data)[0], expected)
    assert change_rois(data, data) == []


def test_carry_is_time_limited_and_never_uses_changed_identity():
    from streamguard.video.tracker import to_gray
    analyzer = make(Broken())
    rng = np.random.default_rng(42)
    pixels = rng.integers(0, 256, (90, 150, 3), dtype=np.uint8)
    tile = np.full((18, 70, 3), 34, np.uint8)
    analyzer._tracks[BOX] = (0, to_gray(pixels[BOX.to_slices()]), tile)
    assert BOX.area and 0 in analyzer._carry(analyzer(Frame.make(1, 150, pixels)))
    changed = pixels.copy()
    changed[BOX.to_slices()] = 42
    assert not analyzer._carry(analyzer(Frame.make(2, 200, changed)))
    assert not analyzer._carry(analyzer(Frame.make(3, 601, pixels)))


def test_invalid_region_and_failed_recognition_do_not_restore_pixels():
    result = make(Broken(), (Rect(-2, 1, 25, 12),))(frame(0))
    assert decide(result.frame, (result,), .5).state == State.BLOCKED


def test_change_guard_covers_new_text_outside_motion_tracks():
    anchor = frame(0)
    f = anchor.image.copy()
    f[70:80, 100:120, 0] = 90
    current = Frame.make(1, 10, f)
    a = Analysis(anchor, (BOX,))
    b = Analysis(frame(2), (BOX,))
    state, out = compose(current, decide(current, (a, b), .1), "auto")
    assert state == State.MASKED and (out[70:80, 100:120] == OPAQUE_BGR).all()


def test_recent_verified_alias_requires_new_detection_and_matching_pixels():
    tile = np.full((18, 70, 3), 34, np.uint8)
    tile.setflags(write=False)
    old = Analysis(frame(0), (BOX,), ((BOX, tile),), (R.READY,))
    current = frame(3)
    job = Analysis(current, (BOX,), states=(R.PROVISIONAL,))
    state, out = compose(current, decide(current, (old, job), .5), "auto")
    assert state == State.REPLACED and np.array_equal(out[BOX.to_slices()], tile)
    assert decide(current, (old, Analysis(current, ())), .5).masks == ()
    assert compose(current, decide(current, (old, Analysis(current, ())), .5), "auto")[0] == State.CLEAR
    expired = frame(51)
    assert compose(expired, decide(expired, (old, Analysis(expired, (BOX,))), 1), "auto")[0] == State.MASKED
    incomplete = Analysis(frame(2), (), complete=False)
    assert compose(current, decide(current, (old, incomplete, job), .5), "auto")[0] == State.MASKED


def test_public_counter_requires_two_identical_analyses_and_expires():
    ocr = SimpleNamespace(device="cpu", recognize_lines=lambda crops: [("Score 800", .999)])
    analyzer = make(ocr)
    states = []
    for i in (0, 10, 70, 600):
        updates = []
        job = analyzer(frame(i))
        analyzer.refine(job, lambda a: updates.append(a) is None)
        result = updates[-1]
        states.append(decide(result.frame, (result,), .5).state)
    # v0.8.3: a confirmed element stays public while its pixels are unchanged and its
    # last confirming read is recent (UiMemory); after the TTL it needs two reads again.
    assert states == [State.MASKED, State.CLEAR, State.CLEAR, State.MASKED]
    assert not analyzer._confirmed_ui(frame(71), BOX, "Score800", .999)
    assert not analyzer._confirmed_ui(frame(72), BOX, "Score 800", .7)
    changed = frame(73).image.copy()
    changed[12, 12] += 1
    assert not analyzer._confirmed_ui(Frame.make(73, 730, changed), BOX, "Score 800", .999)


def test_strokes_protect_small_label_crossing_diagonal_without_global_clearance():
    import cv2
    image = np.full((180, 400, 3), 35, np.uint8)
    cv2.line(image, (215, 15), (160, 179), (180, 130, 100), 12)
    cv2.putText(image, "@Nova31", (170, 100), 0, .39, (255, 255, 255), 1, cv2.LINE_AA)
    f = Frame.make(0, 0, image)
    assert not make(Broken(), ())(f).complete
    entry = make(Broken())(f)
    assert len(entry.rects) > 1
    state, out = compose(f, decide(f, (entry,), .5), "hud")
    assert state == State.MASKED
    assert (out[93:100, 173:214] == OPAQUE_BGR).all()


def test_ui_memory_never_restores_a_changed_element():
    from streamguard.live.ui_memory import UiMemory
    mem = UiMemory(ttl_ms=4000)
    img = frame(0).image.copy()
    img[BOX.y + 4:BOX.y + 10, BOX.x + 2:BOX.x + 40] = 255  # "glyphs"
    mem.store(img, 0, BOX, "Score 800")
    assert mem.valid(img, 1000, BOX)
    other = img.copy()
    other[BOX.y + 2:BOX.y + 14, BOX.x + 45:BOX.x + 65] = 255  # new glyphs appear
    assert not mem.valid(other, 1100, BOX)
    assert not mem.valid(img, 1200, BOX)  # invalidation is permanent
    mem.store(img, 0, BOX, "Score 800")
    assert not mem.valid(img, 4500, BOX)  # expired: a visual match never refreshes it


def test_consensus_needs_three_reads_over_time_and_refuses_name_shaped_lines():
    from streamguard.live.ui_memory import Consensus, instruction_like
    assert instruction_like("Collect all the coins to open the gate")
    assert not instruction_like("alice joined the game")
    assert not instruction_like("Player_12 has the flag now")
    assert not instruction_like("bob: hello there my friends")
    assert not instruction_like("Open the gate")  # too short
    c = Consensus()
    img = frame(0).image.copy()
    img[BOX.y + 4:BOX.y + 10, BOX.x + 2:BOX.x + 40] = 255
    text = "Collect all the coins to open the gate"
    assert not c.observe(img, 0, BOX, text)
    assert not c.observe(img, 700, BOX, text)
    assert not c.observe(img, 1400, BOX, text)  # three reads but < 1.5 s
    assert c.observe(img, 1600, BOX, text)
    assert not c.observe(img, 1700, BOX, "Collect all the keys to open the gate")  # changed text resets
