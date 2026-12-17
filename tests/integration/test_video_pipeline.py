"""Video engine: per-frame leak checks on a synthetic clip with ground truth."""

import numpy as np
import pytest

from streamguard.config import AppConfig
from streamguard.core.errors import OcrUnavailableError
from streamguard.pipeline.static_pipeline import StaticImagePipeline, text_matches
from streamguard.testing.synthetic_video import generate_video
from streamguard.video.frames import ListSink, ListSource
from streamguard.video.protector import FrameState, VideoPolicy, VideoProtector

pytestmark = pytest.mark.ocr

# The synthetic clips scroll their background; disable motion-forced keyframes so these tests
# exercise tracking between keyframes (motion keyframes have their own test).
NO_MOTION = 1e9


@pytest.fixture(scope="module")
def clip(font_library):
    return generate_video(font_library)


@pytest.fixture(scope="module")
def run(clip, ocr_backend, font_library):
    pipe = StaticImagePipeline(AppConfig(), ocr=ocr_backend, fonts=font_library)
    prot = VideoProtector(pipe, VideoPolicy(known_names=clip.names), keyframe_interval=4, motion_threshold=NO_MOTION)
    sink = ListSink()
    report = prot.process(ListSource(clip.frames, clip.fps), sink)
    return sink, report


def _leaks(ocr, frames, truth):
    leaked = []
    for f, t in zip(frames, truth):
        read = ocr.detect(np.array(f.image))
        texts = [w.text for w in read.words + read.lines]
        for name, _ in t.texts:
            if any(text_matches(x, name) for x in texts):
                leaked.append((f.frame_id, name))
    return leaked


def test_every_frame_is_emitted_in_order_with_timestamps(run, clip):
    sink, report = run
    assert [f.frame_id for f in sink.frames] == list(range(len(clip.frames)))
    pts = [f.pts_ms for f in sink.frames]
    assert pts == sorted(pts)
    assert report.frames_in == report.frames_out == len(clip.frames)
    assert report.max_buffered <= 4 + 2 + VideoPolicy().lookahead_frames  # bounded: chunk + look-ahead queue


def test_no_name_readable_in_any_frame(run, clip, ocr_backend):
    sink, _ = run
    assert _leaks(ocr_backend, sink.frames, clip.truth) == []


def test_name_appearing_between_keyframes_is_hidden_from_its_first_frame(run, clip, ocr_backend):
    sink, _ = run
    first = clip.appear
    assert first % 4 != 0, "fixture must make the name appear between keyframes"
    name = clip.names[2]
    for f in sink.frames[first : first + 2]:
        read = ocr_backend.detect(np.array(f.image))
        assert not any(text_matches(w.text, name) for w in read.words + read.lines)


def test_scene_cut_detected_and_no_stale_mask(run, clip):
    sink, report = run
    assert clip.cut in report.cuts
    # On the first frame after the cut, pixels where scene A's moving name was must be the
    # untouched input unless a scene-B name is there now.
    f = sink.frames[clip.cut]
    old_rect = clip.truth[clip.cut - 1].texts[1][1]
    new_rects = [r for _, r in clip.truth[clip.cut].texts]
    if not any(old_rect.intersection(r.pad(12)).area for r in new_rects):
        sl = old_rect.to_slices()
        assert np.array_equal(f.image[sl], clip.frames[clip.cut][sl])


def test_states_and_metrics(run):
    _, report = run
    assert all(s.state in (FrameState.PROTECTED, FrameState.DEGRADED) for s in report.frames)
    assert report.keyframes >= 12
    for key in ("ocr", "tracking", "protect"):
        assert report.timings_ms[key]["p50"] >= 0


class _FailingAfter:
    """OCR backend that fails from the N-th call on (failure injection)."""

    name = "failing"

    def __init__(self, inner, ok_calls):
        self.inner, self.left = inner, ok_calls

    def warmup(self):
        self.inner.warmup()

    def detect(self, image):
        self.left -= 1
        if self.left < 0:
            raise OcrUnavailableError("injected")
        return self.inner.detect(image)


def test_ocr_failure_blocks_instead_of_leaking(clip, ocr_backend, font_library):
    pipe = StaticImagePipeline(AppConfig(), ocr=_FailingAfter(ocr_backend, 3), fonts=font_library)
    prot = VideoProtector(pipe, VideoPolicy(known_names=clip.names), keyframe_interval=4, motion_threshold=NO_MOTION)
    sink = ListSink()
    report = prot.process(ListSource(clip.frames[:16], clip.fps), sink)
    assert len(sink.frames) == 16
    blocked = [s for s in report.frames if s.state is FrameState.BLOCKED]
    assert blocked, "frames after the OCR failure must be blocked"
    for s, f in zip(report.frames, sink.frames):
        if s.state is FrameState.BLOCKED:
            assert not np.array_equal(f.image, clip.frames[s.frame_id])


def test_resolution_change_is_treated_as_cut(clip, ocr_backend, font_library):
    import cv2

    frames = clip.frames[:6] + [cv2.resize(f, (640, 360)) for f in clip.frames[6:10]]
    pipe = StaticImagePipeline(AppConfig(), ocr=ocr_backend, fonts=font_library)
    prot = VideoProtector(pipe, VideoPolicy(known_names=clip.names), keyframe_interval=4, motion_threshold=NO_MOTION)
    sink = ListSink()
    report = prot.process(ListSource(frames, 30), sink)
    assert 6 in report.cuts
    assert sink.frames[7].image.shape[:2] == (360, 640)
    assert _leaks(ocr_backend, sink.frames, clip.truth[:10]) == []


def test_emergency_slate_replaces_everything(clip, ocr_backend, font_library):
    pipe = StaticImagePipeline(AppConfig(), ocr=ocr_backend, fonts=font_library)
    prot = VideoProtector(pipe, VideoPolicy(known_names=clip.names), keyframe_interval=4, motion_threshold=NO_MOTION)
    prot.emergency = True
    sink = ListSink()
    report = prot.process(ListSource(clip.frames[:5], clip.fps), sink)
    assert all(s.state is FrameState.BLOCKED for s in report.frames)


@pytest.fixture(scope="module")
def board(font_library):
    from streamguard.testing.synthetic_video import generate_scoreboard

    return generate_scoreboard(font_library)


def _read_all(ocr, image):
    read = ocr.detect(np.array(image))
    return [w.text for w in read.words + read.lines]


@pytest.mark.parametrize("zones_only", [False, True])
def test_name_zone_hides_undeclared_names_and_keeps_numbers(board, ocr_backend, font_library, zones_only):
    pipe = StaticImagePipeline(AppConfig(), ocr=ocr_backend, fonts=font_library)
    policy = VideoPolicy(name_zones=[board.name_zone], zones_only=zones_only)  # no declared name
    sink = ListSink()
    report = VideoProtector(pipe, policy, keyframe_interval=4, motion_threshold=NO_MOTION).process(ListSource(board.frames, board.fps), sink)
    assert report.frames_out == len(board.frames)
    for f in sink.frames[::3]:
        texts = _read_all(ocr_backend, f.image)
        for name in board.names:
            assert not any(text_matches(t, name) for t in texts), (f.frame_id, name)
    # Quantities outside the name column stay untouched (not mistaken for names).
    texts = _read_all(ocr_backend, sink.frames[0].image)
    assert sum(any(text_matches(t, n) for t in texts) for n in board.numbers) >= 3


def test_text_rules_alone_miss_plain_names(board, ocr_backend, font_library):
    """Documents why the layout signal exists: plain names are invisible to text rules."""
    pipe = StaticImagePipeline(AppConfig(), ocr=ocr_backend, fonts=font_library)
    sink = ListSink()
    VideoProtector(pipe, VideoPolicy(scoreboards=False), keyframe_interval=4, motion_threshold=NO_MOTION).process(
        ListSource(board.frames[:4], board.fps), sink)
    texts = _read_all(ocr_backend, sink.frames[0].image)
    assert any(text_matches(t, n) for n in board.names for t in texts)


def test_scoreboard_layout_hides_undeclared_names_without_any_zone(board, ocr_backend, font_library):
    pipe = StaticImagePipeline(AppConfig(), ocr=ocr_backend, fonts=font_library)
    sink = ListSink()
    VideoProtector(pipe, VideoPolicy(), keyframe_interval=4, motion_threshold=NO_MOTION).process(ListSource(board.frames, board.fps), sink)
    for f in sink.frames[::3]:
        texts = _read_all(ocr_backend, f.image)
        assert not any(text_matches(t, n) for n in board.names for t in texts), f.frame_id
    texts = _read_all(ocr_backend, sink.frames[0].image)
    assert sum(any(text_matches(t, n) for t in texts) for n in board.numbers) >= 3


def test_prescan_hides_a_name_before_the_scoreboard_reveals_it(board, ocr_backend, font_library):
    """A plain name shown alone (frames 0-5) is only recognisable once the scoreboard appears
    (frames 6+). The offline pre-scan learns it first, so it is hidden from frame 0."""
    from PIL import Image

    from streamguard.testing.synthetic import draw_text

    frames = []
    for i, f in enumerate(board.frames):
        if i < 6:
            img = Image.fromarray(np.ascontiguousarray(board.frames[i][:, :, ::-1]))
            base = np.asarray(img).copy()
            base[30:180, 380:] = (base[30:180, 380:] * 0.0 + 40).astype(np.uint8)  # hide the board
            img = Image.fromarray(base)
            draw_text(img, (40, 250), board.names[0], font_library.default(), 26, (250, 250, 250))
            frames.append(np.asarray(img)[:, :, ::-1].copy())
        else:
            frames.append(f)
    pipe = StaticImagePipeline(AppConfig(), ocr=ocr_backend, fonts=font_library)

    def first_frame_leaks(prescan: bool) -> bool:
        prot = VideoProtector(pipe, VideoPolicy(), keyframe_interval=4, motion_threshold=NO_MOTION)
        if prescan:
            assert prot.prescan(ListSource(frames, board.fps), step=2) >= len(board.names) - 1
        sink = ListSink()
        prot.process(ListSource(frames, board.fps), sink)
        return any(text_matches(t, board.names[0]) for t in _read_all(ocr_backend, sink.frames[0].image))

    assert first_frame_leaks(prescan=False)  # documents the problem
    assert not first_frame_leaks(prescan=True)


def test_fast_motion_forces_keyframes_and_duplicates_are_reused(clip, ocr_backend, font_library):
    pipe = StaticImagePipeline(AppConfig(), ocr=ocr_backend, fonts=font_library)
    frames = []
    for f in clip.frames[:12]:
        frames += [f, f.copy()]  # every frame duplicated, as variable-rate recordings do
    sink = ListSink()
    rep = VideoProtector(pipe, VideoPolicy(known_names=clip.names), keyframe_interval=4,
                         motion_threshold=1.0).process(ListSource(frames, clip.fps), sink)
    assert rep.duplicates == 12
    assert rep.motion_keyframes >= 8  # scrolling background > 1.0: every unique frame is read
    for a, b in zip(sink.frames[::2], sink.frames[1::2]):
        assert np.array_equal(a.image, b.image)
    assert _leaks(ocr_backend, sink.frames[::2], clip.truth[:12]) == []


def test_sprite_cache_reuses_verified_replacement_on_static_hud(board, ocr_backend, font_library):
    """A static scoreboard (codec-like noise only): after the first verified keyframe, names
    are composited from the sprite cache (same pixels every frame, no flicker), no leak."""
    pipe = StaticImagePipeline(AppConfig(), ocr=ocr_backend, fonts=font_library)
    rng = np.random.default_rng(3)
    base = board.frames[0].image if hasattr(board.frames[0], "image") else board.frames[0]
    still = [np.clip(base.astype(np.int16) + rng.integers(-1, 2, base.shape), 0, 255).astype(np.uint8)
             for _ in range(9)]
    sink = ListSink()
    prot = VideoProtector(pipe, VideoPolicy(name_zones=[board.name_zone]), keyframe_interval=4,
                          motion_threshold=NO_MOTION)
    prot.dup_tolerance = 0  # exercise the sprite path, not the repeated-frame shortcut
    rep = prot.process(ListSource(still, board.fps), sink)
    assert rep.duplicates == 0
    assert prot.sprites.hits >= 4 * 6  # 4 names x most frames after the first keyframe
    for f in sink.frames:
        texts = _read_all(ocr_backend, f.image)
        for name in board.names:
            assert not any(text_matches(t, name) for t in texts), (f.frame_id, name)
