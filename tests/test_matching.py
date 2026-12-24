"""Tests for fuzzy matching."""

import pytest

from groove_mcp.matching import (
    main_title,
    name_similarity,
    normalize,
    resembles,
    similarity,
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
