from collections import Counter

import numpy as np

from streamguard.core.geometry import Rect
from streamguard.live.coverage import Analysis, State, compose, decide
from streamguard.live.engine import LiveStats
from streamguard.live.layout_guard import PublicEvidence, missing_cells
from streamguard.privacy.failsafe import OPAQUE_BGR
from streamguard.video.frames import Frame


def frame(i, value=0):
    return Frame.make(i, i*100, np.full((300, 540, 3), value, np.uint8))


def test_short_name_gap_needs_table_evidence():
    names = [Rect(20, y, 50, 12) for y in (10, 34, 58)]
    assert not missing_cells(names, (540, 300))
    cells = missing_cells(names + [Rect(110, y, 20, 12) for y in (10, 34, 58, 82)], (540, 300))
    assert Rect(20, 82, 50, 12) in cells
    assert not missing_cells(names[:2], (540, 300))


def test_temporal_reason_and_identity():
    a, b = frame(0), frame(2)
    assert decide(b, (), .5).reason == "no_past"
    assert decide(b, (Analysis(a, ()),), .5).reason == "no_future"
    assert decide(a, (Analysis(frame(0), ()),), .5).reason == "identity"
    assert decide(a, (Analysis(a, (), complete=False),), .5).reason == "unknown_coverage"
    assert decide(frame(1), (Analysis(a, ()), Analysis(b, ())), .05).reason == "temporal_gap"
    assert decide(a, (Analysis(a, (Rect(-1, 0, 3, 5),)),), .5).reason == "invalid_mask"


def test_dense_motion_blocks_and_local_changes_stay_hidden():
    a, c = frame(0), frame(2)
    # v0.8.3: a uniform offset is now explained (lighting); unexplainable dense change is noise.
    b = Frame.make(1, 100, np.random.default_rng(0).integers(0, 256, (300, 540, 3), dtype=np.uint8))
    history = (Analysis(a, ()), Analysis(c, ()))
    events = Counter()
    state, out = compose(b, decide(b, history, .5), "auto", events)
    assert state == State.BLOCKED and out is None and events["motion_dense"] == 1
    img = frame(1).image.copy()
    img[297:, 536:] = 250
    transient = Frame.make(1, 100, img)
    state, out = compose(transient, decide(transient, history, .5), "auto", events)
    assert state == State.MASKED and events["local_change"] == 1
    assert not (out[297:, 536:] == 250).any()


def test_bounded_reason_trace():
    stats = LiveStats()
    for i in range(5000):
        stats.block(i, "output_expired")
    assert len(stats.trace) == 4096
    assert sum(stats.reasons.values()) == stats.slate_frames == 5000
    assert stats.trace[-1] == (4999, "output_expired")


def test_public_command_requires_fresh_matching_evidence():
    evidence = PublicEvidence()
    r = Rect(43, 82, 150, 21)
    reads = {0: (r, "Resume game", .996)}
    assert not evidence.check(frame(1), reads)
    assert not evidence.check(frame(1), reads)
    assert evidence.check(frame(2), reads) == {0}
    assert not evidence.check(frame(3), {0: (r, "Resume game @User", 1.)})
    assert not evidence.check(frame(3), {0: (r, "Resume game", .80)})
    assert not evidence.check(frame(9), reads)
    assert not evidence.check(frame(10), {0: (Rect(210, 80, 150, 21), "Resume game", 1.)})


def test_single_button_or_numeric_name_is_never_public():
    evidence = PublicEvidence()
    for label in ("Shop", "123", "Player", "Edit", "Shop 123", "Settings"):
        for i in range(3):
            assert not evidence.check(frame(i), {0: (Rect(100, 261, 70, 22), label, 1.)})


def test_toolbar_needs_three_distinct_nearby_actions():
    evidence = PublicEvidence()
    reads = {i: (Rect(10+100*i, 260, 96, 22), t, 1.)
             for i, t in enumerate(("Shop", "Inventory", "Settings"))}
    assert not evidence.check(frame(1), reads)
    assert evidence.check(frame(2), reads) == {0, 1, 2}
    assert not evidence.check(frame(3), {0: reads[0], 1: reads[1]})


def test_public_between_frames_needs_both_endpoints_and_exact_pixels():
    from streamguard.live.coverage import RegionState as R
    r = Rect(10, 10, 55, 18)
    a = Analysis(frame(0), (r,), states=(R.CONFIRMED_UI,))
    b = Analysis(frame(2), (r,), states=(R.CONFIRMED_UI,))
    assert not decide(frame(1), (a, b), .5).masks
    # Changed beyond the tolerance: v0.8.4 never publishes the current pixels there; they
    # come from the nearest analysed frame, where the region was confirmed (or opaque).
    changed = frame(1, 40)
    d = decide(changed, (a, b), .5)
    assert d.masks == (r,) or d.partial == (r,)
    state, out = compose(changed, d, "hud")
    assert state is not State.CLEAR
    patch = out[r.to_slices()]
    assert np.all((patch == 0) | (patch == np.array(OPAQUE_BGR, np.uint8)))
    uncertain = Analysis(b.frame, (r,), states=(R.UNCERTAIN,))
    assert decide(frame(1), (a, uncertain), .5).masks == (r,)
    overlap = Rect(24, 10, 12, 12)
    protected = Analysis(b.frame, (r, overlap), states=(R.CONFIRMED_UI, R.SENSITIVE))
    assert decide(frame(1), (a, protected), .5).masks == (overlap,)


def test_status_badge_never_clears_text():
    import cv2
    from streamguard.live.layout_guard import presence_badge
    r = Rect(15, 16, 105, 26)
    im = frame(0).image.copy()
    cv2.circle(im, (23, 29), 6, (0, 245, 50), -1)
    cv2.putText(im, "Sample", (32, 34), 0, .5, (255, 255, 255))
    f = Frame.make(0, 0, im)
    assert presence_badge(f, r)
    assert decide(f, (Analysis(f, (r,)),), .5).masks == (r,)
    assert not presence_badge(frame(0), r)


def test_neutralization_events_are_distinct_from_slate_frames():
    from streamguard.live.engine import LiveEngine
    from streamguard.core.errors import OcrUnavailableError

    class Sink:
        def neutralize(self):
            pass

    for error, cause in [(MemoryError(), "resource_budget"), (OcrUnavailableError("test"), "ocr_failure")]:
        engine = LiveEngine(None, None, Sink())
        engine._fail("analysis", error)
        assert engine.stats.events[cause] == engine.stats.events["sink_neutralized"] == 1
        assert engine.stats.slate_frames == 0


def test_independent_ink_audit_flags_single_surviving_stroke(monkeypatch):
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "tools"))
    from visual_truth import retained, regions
    ink = np.zeros((9, 14, 3), np.uint8)
    ink[1:8, 3:6] = 220
    masked = np.full_like(ink, 34)
    assert retained(ink, masked) == 0
    masked[3, 5] = 220
    assert 0 < retained(ink, masked) < 1
    assert retained(ink, ink) == 1
    assert retained(np.zeros_like(ink), masked) is None
    assert len(regions("A", 75)[0]) == 8
    assert len(regions("A", 140)[0]) == 16
    assert len(regions("B", 120)[0]) == 2
    assert not regions("B", 200)[0]
