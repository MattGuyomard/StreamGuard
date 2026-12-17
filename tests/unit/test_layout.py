from streamguard.classification.layout import is_value, scoreboard_names
from streamguard.core.geometry import Rect
from streamguard.core.types import RegionLevel, RegionSource, TextRegion


def w(text, x, y, h=20, cw=10):
    return TextRegion(f"{text}@{x},{y}", Rect(x, y, cw * len(text), h).as_polygon(), text, 1.0,
                      RegionSource.OCR, RegionLevel.WORD)


def texts(words, ids):
    return sorted(x.text for x in words if x.id in ids)


def test_values():
    for t in ("475", "46.8No", "100.05QnDe", "307,167", "2d 18h", "+30.57B/s", "#3"):
        assert is_value(t), t
    for t in ("Moonfern", "Kettle77", "Height", "a_909"):
        assert not is_value(t), t


def test_name_column_of_a_scoreboard_is_found_header_and_values_are_not():
    words = [w("People", 100, 10), w("Height", 300, 10), w("Energy", 400, 10)]
    for i, (name, a, b) in enumerate([("Moonfern", "475", "46.8No"), ("Talia", "320", "8.45Sx"),
                                       ("Orrin", "270", "7.86Sx"), ("Bram_77", "170", "9.08Qn")]):
        y = 50 + i * 40
        words += [w(name, 102 + i, y), w(a, 300, y), w(b, 400, y)]
    assert texts(words, scoreboard_names(words)) == ["Bram_77", "Moonfern", "Orrin", "Talia"]


def test_ranked_rows_and_perspective_drift():
    words = []
    for i, name in enumerate(["fern", "Quill", "brisk", "Talon"]):
        y = 100 + i * 32
        words += [w(f"#{i + 1}", 50 + 4 * i, y), w(name, 80 + 4 * i, y), w(f"{3 * i + 1}.5Qn", 220 + 6 * i, y)]
    assert texts(words, scoreboard_names(words)) == ["Quill", "Talon", "brisk", "fern"]


def test_sentences_with_numbers_and_single_rows_are_not_names():
    words = []
    for i in range(4):  # "Play for 30 minutes" x4, aligned
        y = 100 + i * 30
        words += [w("Play", 50, y), w("for", 100, y), w("30", 140, y), w("minutes", 170, y)]
    words += [w("Height:", 600, 20), w("0m", 680, 20)]  # one HUD row, no column
    assert scoreboard_names(words) == set()


def test_misread_values_and_column_growth_but_not_headers():
    words = [w("People", 100, 10), w("Height", 300, 10)]
    rows = [("Moonfern", "Tld", "0h"), ("Talia", "10d", "11h"), ("Orrin", "6d", "19h"),
            ("Bram", "??", "")]  # last row: value unreadable, joined by column growth
    for i, (name, a, b) in enumerate(rows):
        y = 50 + i * 40
        words.append(w(name, 100, y))
        if a != "??":
            words += [w(a, 300, y), w(b, 340, y)]
    assert texts(words, scoreboard_names(words)) == ["Bram", "Moonfern", "Orrin", "Talia"]
