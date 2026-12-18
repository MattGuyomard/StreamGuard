"""v0.8.3 camera-motion compensation: explained scenery, never an unexplained label."""
import cv2
import numpy as np

from streamguard.core.geometry import Rect
from streamguard.live.coverage import Analysis, State, compose, decide
from streamguard.privacy.failsafe import OPAQUE_BGR
from streamguard.video.frames import Frame

W, H = 640, 360


def scene(dx):
    rng = np.random.default_rng(7)
    big = cv2.GaussianBlur(rng.integers(0, 256, (H, W + 80, 3), dtype=np.uint8), (0, 0), 3)
    big = cv2.normalize(big, None, 0, 255, cv2.NORM_MINMAX)
    return np.ascontiguousarray(big[:, 40 + dx:40 + dx + W])


def test_camera_pan_is_explained_and_not_blanked():
    a, c = Frame.make(0, 0, scene(0)), Frame.make(2, 200, scene(8))
    f = Frame.make(1, 100, scene(4))
    state, out = compose(f, decide(f, (Analysis(a, ()), Analysis(c, ())), .5), "auto")
    assert state is not State.BLOCKED
    opaque = np.all(out == OPAQUE_BGR, axis=2).mean()
    assert opaque < .35  # was a full slate with the zero-tolerance pixel guard


def test_new_label_on_a_panning_frame_stays_covered():
    a, c = Frame.make(0, 0, scene(0)), Frame.make(2, 200, scene(8))
    img = scene(4)
    cv2.putText(img, "Nova31", (200, 180), cv2.FONT_HERSHEY_SIMPLEX, .8, (255, 255, 255), 2)
    f = Frame.make(1, 100, img)
    state, out = compose(f, decide(f, (Analysis(a, ()), Analysis(c, ())), .5), "auto")
    label = Rect(198, 160, 100, 26)
    ink = np.all(img[label.to_slices()] >= 250, axis=2)
    assert state is State.BLOCKED or not np.any(np.all(out[label.to_slices()] == img[label.to_slices()], axis=2) & ink)


def test_detected_region_is_carried_along_the_motion():
    base = scene(0)
    cv2.putText(base, "Nova31", (300, 120), cv2.FONT_HERSHEY_SIMPLEX, .8, (255, 255, 255), 2)
    box = Rect(296, 98, 104, 30)
    shifted = np.ascontiguousarray(np.roll(base, -6, axis=1))
    a = Analysis(Frame.make(0, 0, base), (box,))
    c = Analysis(Frame.make(2, 200, np.ascontiguousarray(np.roll(base, -12, axis=1))), (Rect(284, 98, 104, 30),))
    f = Frame.make(1, 100, shifted)
    state, out = compose(f, decide(f, (a, c), .5), "auto")
    moved = Rect(290, 98, 104, 30)
    ink = np.all(shifted[moved.to_slices()] >= 250, axis=2)
    assert ink.any()
    assert state is State.BLOCKED or not np.any(np.all(out[moved.to_slices()] == shifted[moved.to_slices()], axis=2) & ink)
