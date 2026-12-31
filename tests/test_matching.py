"""Tests for fuzzy matching."""

import pytest

from groove_mcp.matching import (
    credit_similarity,
    has_unusual_capitals,
    in_other_alphabet,
    is_described,
    is_led_by,
    is_named,
    is_other_name,
    is_same_artist,
    main_title,
    name_similarity,
    normalize,
    resembles,
    similarity,
    simpler_name,
    split_precision,
    track_score,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Hôtel  Costes", "hotel costes"),
        ("Get Lucky (feat. Pharrell Williams)", "get lucky"),
        ("Get Lucky ft. Pharrell", "get lucky"),
        ("One More Time [Radio Edit]", "one more time"),
        ("(What's the Story)", "what s the story"),
        ("ダフト・パンク", normalize("ダフト・パンク")),
    ],
)
def test_normalize(text, expected):
    assert normalize(text) == expected != ""


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Executioner's Tax (Swing of the Axe)", "Executioner's Tax"),
        ("Frog (feat. Liv Grace) [Radio Edit]", "Frog"),
        ("Deep Down feat. Never Dull", "Deep Down"),
        ("(What's the Story)", "(What's the Story)"),
    ],
)
def test_main_title(title, expected):
    assert main_title(title) == expected


def test_similarity():
    assert similarity("Beyoncé", "BEYONCE") == 1
    assert similarity("Aznavour", "Charles Aznavour") > 0.6
    assert similarity("Justice", "Metallica") < 0.5
    assert similarity(None, "x") == similarity("", "x") == 0


def test_the_requested_version_is_preferred():
    def score(asked, found):
        return track_score(asked, "Daft Punk", found, "Daft Punk")

    assert score("One More Time", "One More Time") > score(
        "One More Time", "One More Time (Live)"
    )
    assert score("One More Time (Live)", "One More Time (Live)") > score(
        "One More Time (Live)", "One More Time"
    )


def test_right_title_by_the_wrong_artist_is_a_miss():
    assert track_score("One More Time", "Daft Punk", "One More Time", "Britney") < 0.6


@pytest.mark.parametrize(
    ("asked", "found", "expected"),
    [
        ("Aisagasu", "aisagasu eye shadow", True),
        ("The Beatles", "Beatles", True),
        ("Metalica", "Metallica", True),
        ("Aisagasu", "BABYMETAL", False),
        ("SiM", "Similar Artist", False),  # whole words only
        ("", "Anything", False),
    ],
)
def test_resembles(asked, found, expected):
    assert resembles(asked, found) is expected


def test_names_with_a_second_name():
    found = "Olly Alexander (Years & Years)"

    assert name_similarity("Years & Years", found) == 1
    assert name_similarity("Olly Alexander", found) == 1
    assert name_similarity("Someone Else", found) < 0.6
    assert name_similarity("x", None) == 0
    assert track_score("King", "Years & Years", "King", found) == 1


@pytest.mark.parametrize(
    ("name", "title", "expected"),
    [
        ("muzica de nuntă", "Muzica nunta 2024", True),
        ("muzica de nunta", "Música de Ninar 👶", False),
        ("muzica populara", "Musica popular portuguesa", False),
        ("thrash metal", "[Metal] best_of Thrash", True),
        ("eurodance", "Euro Dance 90", True),
        ("lo-fi", "Lofi beats", True),
        ("hore", "Choregraphies", False),  # whole words only
        ("シティポップ", "シティポップ名曲", True),
        ("русский рок", "Рок русский", True),
        ("d&b", "Best of D&B", True),
        ("d&b", "R&B hits", False),
        ("la", "Tout sauf ça", False),
        ("!?", "Anything", False),
    ],
)
def test_is_named(name, title, expected):
    assert is_named(name, title) is expected


def test_simpler_name():
    assert simpler_name("muzica de nuntă") == "nunta"
    assert simpler_name("thrash metal") == ""
    assert simpler_name("music") == ""


@pytest.mark.parametrize(
    ("name", "band", "expected"),
    [
        ("hide", "hide with Spread Beaver", True),
        ("Bob Marley", "Bob Marley & The Wailers", True),
        ("Florence", "Florence + The Machine", True),
        ("Joan Jett", "Joan Jett and the Blackhearts", True),
        ("Beyonce", "Beyoncé & Friends", True),
        ("hide", "hide", False),
        ("hide", "Hideyuki Hashimoto", False),
        ("Earth", "Earth, Wind & Fire", False),
        ("Queen", "Queens of the Stone Age", False),
        ("Queen", "Queen Omega", False),
        ("Wailers", "Bob Marley & The Wailers", False),
        ("", "& Friends", False),
    ],
)
def test_is_led_by(name, band, expected):
    assert is_led_by(name, band) is expected


@pytest.mark.parametrize(
    ("asked", "found", "expected"),
    [
        ("Gruppa krovi", "Группа крови", True),
        ("Gekkouka", "月光花", True),
        ("月光花", "Gekkouka", True),
        ("Zemfira", "Zемфира", True),  # a Latin letter among others
        ("Gyongyhaju lany", "Gyöngyhajú lány", False),
        ("Кино", "Группа крови", False),
        ("1999", "Song 2", False),
    ],
)
def test_in_other_alphabet(asked, found, expected):
    assert in_other_alphabet(asked, found) is expected


def test_has_unusual_capitals():
    assert all(map(has_unusual_capitals, ["LiSA", "BoA", "McFly"]))
    assert not any(map(has_unusual_capitals, ["lisa", "LISA", "Lisa", "Daft Punk"]))


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Jupiter (visual kei)", ("Jupiter", "visual kei")),
        ("Jupiter [visual kei]", ("Jupiter", "visual kei")),
        ("Jupiter", ("Jupiter", "")),
        ("(hed) p.e.", ("(hed) p.e.", "")),
        ("(G)I-DLE", ("(G)I-DLE", "")),
        ("(sic)", ("(sic)", "")),
    ],
)
def test_split_precision(name, expected):
    assert split_precision(name) == expected


@pytest.mark.parametrize(
    ("name", "other", "expected"),
    [
        ("Covenant (metal)", "covenant", True),  # any of them
        ("Covenant (metal)", "Covenant [Metal]", True),
        ("Covenant (metal)", "Covenant (pop)", False),
        ("Covenant", "Covenant (pop)", False),
        ("Covenant", "Jupiter", False),
    ],
)
def test_is_same_artist(name, other, expected):
    assert is_same_artist(name, other) is expected


@pytest.mark.parametrize(
    ("precision", "expected"),
    [
        ("visual kei", True),
        ("the visual-kei group", True),
        ("Japanese", True),
        ("band", True),
        ("singer", False),
        ("Japanese house", False),
    ],
)
def test_is_described(precision, expected):
    assert is_described(precision, ["Japanese visual kei band", None, "JP"]) is expected


@pytest.mark.parametrize(
    ("asked", "found", "credited"),
    [
        ("Tom Misch & Yussef Dayes", "Tom Misch", True),
        ("Chelsea Wolfe and Converge", "Converge", True),
        ("Tyler, The Creator", "Tyler, The Creator", True),
        ("Skee Mask", "Samia", False),
        ("Nick Cave & Warren Ellis", "Nick Drake", False),
        ("Tom Misch & Yussef Dayes", None, False),
    ],
)
def test_one_of_the_artists_may_be_credited_alone(asked, found, credited):
    assert (credit_similarity(asked, found) >= 0.9) is credited


@pytest.mark.parametrize(
    ("asked", "found", "expected"),
    [
        ("Tena", "YENA", True),
        ("Adela", "Adele", True),
        ("Anna", "Annabelle", True),
        ("Tena", "TENA", False),
        ("Pink", "P!nk", False),
        ("Ke$ha", "Kesha", False),
        ("ACDC", "AC/DC", False),
        ("JayZ", "JAY-Z", False),
        ("Bjork", "Björk", False),
        ("Cure", "The Cure", False),
        ("Soobin", "Soobin Hoàng Sơn", False),
        ("Olica & Nick IT", "Olica", False),
        ("優里", "Yuuri (優里)", False),
        ("Metalica", "Metallica", False),
        ("Jung Kook", "Jungkook", False),
        ("La Cima Cartel", "La Cima", False),
        ("!!!", "Chk Chk Chk", False),
    ],
)
def test_a_short_name_with_another_letter_is_someone_else(asked, found, expected):
    assert is_other_name(asked, found) is expected


def test_the_full_credit_is_better_than_a_part_of_it():
    asked = "Florence & The Machine"

    assert credit_similarity(asked, "The Machine") < credit_similarity(asked, asked)
