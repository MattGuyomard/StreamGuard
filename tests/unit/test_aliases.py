from streamguard.anonymize.aliases import AliasManager, ReplacementMode


def test_numbered_aliases_are_stable_per_session():
    m = AliasManager()
    a = m.alias_for("DarkShadow92", ReplacementMode.NUMBERED)
    b = m.alias_for("NightWolf", ReplacementMode.NUMBERED)
    assert a == "Joueur 01"
    assert b == "Joueur 02"
    assert m.alias_for("darkshadow92 ", ReplacementMode.NUMBERED) == "Joueur 01"


def test_placeholder_anonymous_custom_and_mask():
    m = AliasManager()
    assert m.alias_for("X", ReplacementMode.PLACEHOLDER) == "<Joueur>"
    assert m.alias_for("X", ReplacementMode.ANONYMOUS) == "Anonyme"
    assert m.alias_for("X", ReplacementMode.CUSTOM, custom="Streamer") == "Streamer"
    assert m.alias_for("X", ReplacementMode.MASK) is None


def test_generated_alias_consistent_and_not_derived_from_name():
    m1, m2 = AliasManager(), AliasManager()
    names = [f"Player{i}" for i in range(30)]
    a1 = [m1.alias_for(n, ReplacementMode.GENERATED) for n in names]
    assert a1 == [m1.alias_for(n, ReplacementMode.GENERATED) for n in names]
    a2 = [m2.alias_for(n, ReplacementMode.GENERATED) for n in names]
    # A fresh session key must give a different mapping (not a deterministic function of the name).
    assert a1 != a2
    assert all(n not in a for n, a in zip(names, a1))


def test_original_names_not_kept_in_plain_text():
    m = AliasManager()
    m.alias_for("SecretName", ReplacementMode.NUMBERED)
    m.alias_for("SecretName", ReplacementMode.GENERATED)
    assert "SecretName" not in repr(vars(m)) if hasattr(m, "__dict__") else True
    for key in m._numbers:  # noqa: SLF001 - verifying the privacy property
        assert "secretname" not in key.lower()


def test_unknown_text_numbered_gets_new_number_each_time():
    m = AliasManager()
    assert m.alias_for(None, ReplacementMode.NUMBERED) == "Joueur 01"
    assert m.alias_for(None, ReplacementMode.NUMBERED) == "Joueur 02"


def test_reset_starts_new_session():
    m = AliasManager()
    m.alias_for("A", ReplacementMode.NUMBERED)
    m.reset()
    assert m.alias_for("B", ReplacementMode.NUMBERED) == "Joueur 01"


def test_ocr_variants_share_one_alias_but_different_players_do_not():
    from streamguard.anonymize.aliases import AliasManager, ReplacementMode, same_player

    m = AliasManager()
    n = ReplacementMode.NUMBERED
    a = m.alias_for("Harbor902", n)
    assert m.alias_for("Harb0r902", n) == a  # 0/o
    assert m.alias_for("Hanbor902", n) == a  # one misread letter
    assert m.alias_for("Harbo", n) == a  # fragment cut at the image edge
    assert m.alias_for("Harbor903", n) != a  # other digits: other player
    assert m.alias_for("Moonfern", n) != a
    assert not same_player("Player", "Player2")
    assert not same_player("Talia", "Tania7")
    assert same_player("S4rc4stic", "54rc4stic")
    assert same_player("nlcwrld", "nicwrld")
