from streamguard.classification.rules import Category, RuleBasedClassifier
from streamguard.core.geometry import Rect
from streamguard.core.types import RegionLevel, RegionSource, TextRegion


def r(text):
    return TextRegion("x", Rect(0, 0, 10, 10).as_polygon(), text, 0.99, RegionSource.OCR, RegionLevel.WORD)


def test_known_name_is_player_name_high_score():
    c = RuleBasedClassifier(known_names=["DarkShadow92"])
    res = c.classify(r("darkshadow92"))
    assert res.category is Category.PLAYER_NAME
    assert res.score >= 0.9


def test_coordinates():
    c = RuleBasedClassifier()
    for t in ["X: 1234 Y: -88", "1234, -567", "-12.5 / 64.0 / 220"]:
        assert c.classify(r(t)).category is Category.COORDINATES, t


def test_server_and_codes():
    c = RuleBasedClassifier()
    assert c.classify(r("EU-West #4417")).category is Category.SERVER_INFO
    assert c.classify(r("192.168.1.20:28015")).category is Category.SERVER_INFO
    assert c.classify(r("Code: XK7P9Q")).category is Category.SESSION_CODE


def test_gamer_tag_heuristic_is_only_a_suggestion():
    c = RuleBasedClassifier()
    res = c.classify(r("xX_Pyro_Xx"))
    assert res.category is Category.PLAYER_NAME
    assert res.score < 0.9


def test_common_words_not_sensitive():
    c = RuleBasedClassifier()
    for t in ["killed", "Health", "Inventory", "100"]:
        assert c.classify(r(t)).category in (Category.NON_SENSITIVE, Category.UNKNOWN), t


def test_manual_region_unknown():
    c = RuleBasedClassifier()
    assert c.classify(r(None)).category is Category.UNKNOWN
