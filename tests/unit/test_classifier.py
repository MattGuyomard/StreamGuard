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


def test_game_quantities_and_grouped_numbers_are_not_names_or_coordinates():
    c = RuleBasedClassifier()
    for t in ("46.8No", "9.35T", "16.16M", "+30.57B/s", "x1.2", "307,167", "1 250 000"):
        assert c.classify(r(t)).category is Category.NON_SENSITIVE, t
    assert c.classify(r("12, 34")).category is Category.COORDINATES
    assert c.classify(r("Kettle77")).category is Category.PLAYER_NAME


def test_learned_names_are_recognised_by_text_and_kept_in_memory_only():
    c = RuleBasedClassifier()
    assert c.classify(r("Talia")).category is not Category.PLAYER_NAME
    assert not c.learn("Talia")  # plain word: needs a second structural sighting
    assert c.learn("talia") and not c.learn("Talia") and not c.learn("ab")
    assert c.classify(r("Talia")).category is Category.PLAYER_NAME
    assert c.learn("Kettle77")  # gamer-tag shape: learned at once
    assert c.known_count == 2


def test_learning_rejects_ui_words_shouts_and_fragments():
    c = RuleBasedClassifier(learn_confirmations=1)
    for w in ("and", "Auto", "YOU", "party", "Claimed", "use", "+10%"):
        assert not c.learn(w), w
    assert c.learn("Moonfern")
    assert not c.learn("Moon") and not c.learn("fern")  # fragments of a known name
    assert c.known_count == 1


def test_handles_truncations_and_ocr_variants_of_known_names():
    c = RuleBasedClassifier(["Harbor902", "Quill58213"])
    assert c.classify(r("@Marlow7...")).category is Category.PLAYER_NAME
    assert c.classify(r("Harbor...")).category is Category.PLAYER_NAME
    assert c.classify(r("Harbor…")).category is Category.PLAYER_NAME
    assert c.classify(r("Qu1ll58213")).category is Category.PLAYER_NAME
    assert c.classify(r("Crystals")).category is not Category.PLAYER_NAME
    assert c.classify(r("Settings")).category is not Category.PLAYER_NAME


def test_partial_readings_of_known_names_are_names():
    c = RuleBasedClassifier(["Quill58213", "Harbor902"])
    assert c.classify(r("Quill582")).category is Category.PLAYER_NAME  # cut reading
    assert c.classify(r("Qui11S8213")).category is Category.PLAYER_NAME  # confusions
    # "Harbor903" is still protected (close to a name); only its alias differs (test_aliases)
