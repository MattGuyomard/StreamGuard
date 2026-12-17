import numpy as np

from streamguard.core.geometry import Rect
from streamguard.video.sprites import SpriteCache


def _scene(dx=0, text_value=255):
    img = np.full((120, 200, 3), 40, np.uint8)
    img[50:62, 60 + dx : 110 + dx] = text_value  # "text" block
    return img


def _protected(img, dx=0):
    out = img.copy()
    out[46:66, 56 + dx : 114 + dx] = (10, 200, 30)  # replacement drawn over the zone
    return out


def test_hit_on_same_pixels_and_translation():
    c = SpriteCache()
    img = _scene()
    assert c.put("n", Rect(60, 50, 50, 12), Rect(56, 46, 58, 20), img, _protected(img), 0)
    moved = _scene(dx=7)
    m = c.match("n", Rect(67, 50, 50, 12), moved, 1)
    assert m is not None
    z, sp = m
    out = moved.copy()
    SpriteCache.paste(out, z, sp)
    assert np.array_equal(out, _protected(moved, dx=7))


def test_miss_when_original_pixels_changed():
    c = SpriteCache()
    img = _scene()
    c.put("n", Rect(60, 50, 50, 12), Rect(56, 46, 58, 20), img, _protected(img), 0)
    assert c.match("n", Rect(60, 50, 50, 12), _scene(text_value=120), 1) is None  # style changed
    assert c.match("other", Rect(60, 50, 50, 12), img, 1) is None  # unknown text
    c.clear()
    assert c.match("n", Rect(60, 50, 50, 12), img, 2) is None  # invalidated (cut)


def test_age_limit():
    c = SpriteCache(max_age_frames=10)
    img = _scene()
    c.put("n", Rect(60, 50, 50, 12), Rect(56, 46, 58, 20), img, _protected(img), 0)
    assert c.match("n", Rect(60, 50, 50, 12), img, 5) is not None
    assert c.match("n", Rect(60, 50, 50, 12), img, 20) is None


def test_columns_group_left_aligned_rows_even_in_perspective():
    from streamguard.video.protector import Detection, VideoProtector

    rows = [Detection(f"Name{i}", Rect(100 + 4 * i, 50 + 40 * i, 90, 14 + (i % 3) * 2)) for i in range(6)]
    other = [Detection("Lone", Rect(600, 60, 60, 14)), Detection("Held", Rect(100, 400, 60, 14), held=True)]
    cols = VideoProtector._columns(rows + other)
    assert len(cols) == 1
    assert {d.text for d in cols[0]} == {d.text for d in rows}
