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


@pytest.fixture(scope="module")
def clip(font_library):
    return generate_video(font_library)


@pytest.fixture(scope="module")
def run(clip, ocr_backend, font_library):
    pipe = StaticImagePipeline(AppConfig(), ocr=ocr_backend, fonts=font_library)
    prot = VideoProtector(pipe, VideoPolicy(known_names=clip.names), keyframe_interval=4)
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
    assert report.max_buffered <= 4 + 2  # bounded lookahead buffer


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
    prot = VideoProtector(pipe, VideoPolicy(known_names=clip.names), keyframe_interval=4)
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
    prot = VideoProtector(pipe, VideoPolicy(known_names=clip.names), keyframe_interval=4)
    sink = ListSink()
    report = prot.process(ListSource(frames, 30), sink)
    assert 6 in report.cuts
    assert sink.frames[7].image.shape[:2] == (360, 640)
    assert _leaks(ocr_backend, sink.frames, clip.truth[:10]) == []


def test_emergency_slate_replaces_everything(clip, ocr_backend, font_library):
    pipe = StaticImagePipeline(AppConfig(), ocr=ocr_backend, fonts=font_library)
    prot = VideoProtector(pipe, VideoPolicy(known_names=clip.names), keyframe_interval=4)
    prot.emergency = True
    sink = ListSink()
    report = prot.process(ListSource(clip.frames[:5], clip.fps), sink)
    assert all(s.state is FrameState.BLOCKED for s in report.frames)
