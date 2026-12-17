from streamguard.video.audit import name_readable


def test_short_names_need_an_exact_word_long_names_are_fuzzy():
    assert not name_readable(["Settings"], "Ting")
    assert name_readable(["Ting 50"], "Ting")
    assert name_readable(["Harb0r902"], "Harbor902")
    assert not name_readable(["Joueur 12"], "Harbor902")
