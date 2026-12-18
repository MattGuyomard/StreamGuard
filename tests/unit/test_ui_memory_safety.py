"""v0.8.4 targeted checks: interface memory and public restoration never authorise
changed or sensitive pixels (risks listed in the 0.8.4 review, verified by tests)."""
import cv2
import numpy as np
import pytest

from streamguard.core.geometry import Rect
from streamguard.live.coverage import Analysis, RegionState as R, State, base, compose, decide
from streamguard.live.layout_guard import GroupEvidence
from streamguard.live.ui_memory import Consensus, UiMemory, ink_stable
from streamguard.privacy.failsafe import OPAQUE_BGR
from streamguard.video.frames import Frame


def text_img(text, fg=235, bg=30, scale=.7, thick=2, w=460, h=28):
    a = np.full((h, w), bg, np.uint8)
    cv2.putText(a, text, (4, 21), 0, scale, fg, thick, cv2.LINE_AA)
    return a


@pytest.mark.parametrize("before,after", [
    ("Kestrel", "Rowan77"),            # two texts of the same size
    ("Player12", "Player13"),          # one changed character
    ("Score 120", "Score 128"),
    ("Store", "Stare"),                # short name resembling a command
    ("Map", "Mop"),
    ("Reach the tower before sunset", "Reach the tower before sunset Al"),  # name appears
    ("Reach the tower before sunset", "Reach Al tower before sunset"),
])
@pytest.mark.parametrize("style", [dict(), dict(thick=1, scale=.5), dict(fg=70, bg=40)])
def test_changed_glyphs_are_never_stable(before, after, style):
    assert not ink_stable(text_img(before, **style), text_img(after, **style))


def test_same_glyphs_over_moving_background_stay_stable():
    def over(seed, text="Settings"):
        a = cv2.GaussianBlur(np.random.default_rng(seed).integers(0, 140, (28, 260), dtype=np.uint8), (0, 0), 1.2)
        cv2.putText(a, text, (4, 21), 0, .7, 240, 2, cv2.LINE_AA)
        return a
    assert ink_stable(over(1), over(2))
    assert not ink_stable(over(1), over(2, "Settinqs"))


def test_faint_text_is_never_remembered():
    faint = text_img("Kestrel", fg=55, bg=40)
    assert not ink_stable(faint, faint)


def frame_with(i, text, size=(120, 480)):
    img = np.full((*size, 3), 30, np.uint8)
    cv2.putText(img, text, (10, 40), 0, .7, (235, 235, 235), 2, cv2.LINE_AA)
    return Frame.make(i, i * 100, img)


def test_memory_refuses_a_changed_text_at_identical_geometry():
    box = Rect(6, 18, 200, 30)
    memory = UiMemory()
    memory.store(frame_with(0, "Party").image, 0, box, "Party")
    assert memory.valid(frame_with(1, "Party").image, 100, box)
    assert not memory.valid(frame_with(2, "Panty").image, 200, box)   # changed letter
    assert not memory.valid(frame_with(3, "Party").image, 300, box)   # entry was removed


def test_consensus_never_confirms_a_name_inside_a_sentence():
    box = Rect(6, 18, 440, 30)
    c = Consensus()
    reads = ["Reach the tower before sunset", "Reach the tower before sunset",
             "Reach Al tower before sunset"]
    results = [c.observe(frame_with(i, t).image, i * 800, box, t) for i, t in enumerate(reads)]
    assert results == [False, False, False]


def group_frame(i, words, y=60):
    img = np.full((120, 900, 3), 30, np.uint8)
    for j, w in enumerate(words):
        cv2.putText(img, w, (10 + 170 * j, y), 0, .7, (235, 235, 235), 2, cv2.LINE_AA)
    return Frame.make(i, i * 800, img)


def group_reads(frame, words, y=60):
    gray = cv2.cvtColor(frame.image, cv2.COLOR_BGR2GRAY)
    out = {}
    for j, w in enumerate(words):
        x0 = 10 + 170 * j
        x, yy, bw, bh = cv2.boundingRect((gray[:, x0:x0 + 160] > 120).astype(np.uint8))
        out[j] = (Rect(x0 + x, yy, bw, bh), w, .99)
    return out


def test_group_needs_time_and_never_takes_name_shaped_members():
    words = ["Map", "Party", "Craft", "Emotes"]
    g = GroupEvidence()
    first = g.observe(group_frame(0, words), group_reads(group_frame(0, words), words))
    assert not first                                   # a single observation is never enough
    f = group_frame(3, words)
    assert g.observe(f, group_reads(f, words)) == {0, 1, 2, 3}
    tagged = ["Map", "Party7", "x_Craft", "EmoTes"]    # digits, separators, camelCase
    g2 = GroupEvidence()
    for i in (0, 3):
        f = group_frame(i, tagged)
        result = g2.observe(f, group_reads(f, tagged))
    assert not result


def test_group_refuses_a_changed_member():
    words = ["Map", "Party", "Craft", "Emotes"]
    g = GroupEvidence()
    f = group_frame(0, words)
    g.observe(f, group_reads(f, words))
    changed = ["Map", "Panty", "Craft", "Emotes"]
    f = group_frame(3, changed)
    assert 1 not in g.observe(f, group_reads(f, changed))


def test_public_restoration_never_overrides_a_transported_mask():
    """A sensitive region moving into confirmed public text stays opaque."""
    h, w = 200, 400
    rng = np.random.default_rng(3)
    bg = cv2.GaussianBlur(rng.integers(0, 255, (h, w + 40, 3), dtype=np.uint8), (0, 0), 2)
    public = Rect(100, 90, 160, 24)

    def img(dx, name_x):
        im = np.ascontiguousarray(bg[:, dx:dx + w])
        cv2.rectangle(im, (public.x, public.y), (public.x2, public.y2), (30, 30, 30), -1)
        cv2.putText(im, "Party", (public.x + 4, public.y + 18), 0, .6, (235, 235, 235), 2)
        cv2.putText(im, "Nova31", (name_x, 104), 0, .6, (255, 255, 255), 2)
        return im
    name_a, name_b = Rect(20, 88, 80, 22), Rect(36, 88, 80, 22)
    a = Analysis(Frame.make(0, 0, img(0, 22)), (public, name_a), states=(R.CONFIRMED_UI, R.SENSITIVE))
    b = Analysis(Frame.make(2, 200, img(8, 38)), (public, name_b), states=(R.CONFIRMED_UI, R.SENSITIVE))
    current = img(4, 96)   # the name jumped onto the public label
    f = Frame.make(1, 100, current)
    state, out = compose(f, decide(f, (a, b), .5), "auto")
    if state is State.BLOCKED:
        return
    ink = np.all(current >= 250, axis=2)
    ink[:, :96] = False
    leaked = np.all(out == current, axis=2) & ink
    assert not leaked.any()
