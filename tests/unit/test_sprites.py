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


def test_bounds_split_stacked_lines_so_replacements_cannot_overlap():
    from streamguard.video.protector import Detection, VideoProtector

    name = Detection("Harbor902", Rect(100, 100, 80, 22))
    handle = Detection("@harbor", Rect(100, 118, 80, 22))  # boxes overlap by 4 px
    b = VideoProtector._bounds([name, handle], 640, 360)
    assert b[0].y2 <= b[1].y  # name stops where the @id starts
    assert b[0].y2 == (name.rect.y2 + handle.rect.y) // 2


def test_at_ids_keep_their_form_and_share_the_card_number():
    from streamguard.anonymize.aliases import AliasManager, ReplacementMode

    m = AliasManager()
    m.link("@marlow_7", "Marlow")
    assert m.alias_for("Marlow", ReplacementMode.NUMBERED) == "Joueur 01"
    assert m.alias_for("@marlow_7", ReplacementMode.NUMBERED) == "@Joueur01"
    assert m.alias_for("@marlow_7", ReplacementMode.PLACEHOLDER) == "@Joueur"


def test_planar_tracker_follows_a_panel_under_perspective():
    import cv2
    from streamguard.video.tracker import PlanarTracker

    rng = np.random.default_rng(0)
    base = (rng.random((240, 320)) * 255).astype(np.uint8)
    base = cv2.GaussianBlur(base, (0, 0), 1.0)
    rects = [Rect(120, 100, 60, 14), Rect(120, 120, 60, 14)]
    t = PlanarTracker()
    tr = t.start(base, rects)
    prev = base
    for k in range(1, 6):
        Hm = np.array([[1 + 0.01 * k, 0.005 * k, 3 * k], [0, 1 + 0.01 * k, 2 * k], [1e-5 * k, 0, 1]])
        cur = cv2.warpPerspective(base, Hm, (320, 240))
        tr = t.step(tr, prev, cur, rects)
        prev = cur
        assert not tr.lost
        c = cv2.perspectiveTransform(np.float32([[[120, 100]]]), Hm)[0, 0]
        assert abs(tr.rects[0].x - c[0]) <= 2 and abs(tr.rects[0].y - c[1]) <= 2


def test_planar_tracker_reports_lost_on_a_cut():
    from streamguard.video.tracker import PlanarTracker

    rng = np.random.default_rng(1)
    a = (rng.random((240, 320)) * 255).astype(np.uint8)
    b = (rng.random((240, 320)) * 255).astype(np.uint8)
    t = PlanarTracker()
    tr = t.start(a, [Rect(100, 100, 60, 14)])
    assert t.step(tr, a, b, [Rect(100, 100, 60, 14)]).lost


def test_column_members_catch_names_read_in_pieces():
    from streamguard.core.types import RegionLevel, RegionSource, TextRegion
    from streamguard.video.protector import Detection, VideoPolicy, VideoProtector

    class _P:  # pipeline stub: _column_members needs no OCR
        pass

    prot = VideoProtector.__new__(VideoProtector)
    prot.policy = VideoPolicy()
    from streamguard.classification.rules import RuleBasedClassifier
    prot.classifier = RuleBasedClassifier()
    found = [Detection(f"Name{i}x", Rect(100, 50 + 20 * i, 60, 12)) for i in (0, 1, 3, 4)]
    def reg(t, x, y, h=12):
        return TextRegion(t, Rect(x, y, 30, h).as_polygon(), t, 1.0, RegionSource.OCR, RegionLevel.WORD)
    regions = [reg("Fl", 101, 90), reg("6d 19h", 200, 90), reg("YOU", 100, 150), reg("HEADER", 100, 0), reg("PEARLS HOVERED", 101, 32)]
    extra = VideoProtector._column_members(prot, regions, found)
    assert [d.text for d in extra] == ["Fl"]
