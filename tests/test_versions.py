"""Tests for the versions of songs, on titles found on Deezer."""

import pytest

from groove_mcp.versions import (
    has_version,
    is_imitation,
    is_other_version,
    is_remake,
    is_shorter_twin,
    is_unofficial_edit,
    preference,
    song_key,
    song_keys,
    version_rank,
    without_version,
)


@pytest.mark.parametrize(
    ("title", "album", "rank"),
    [
        ("Mr. Vain", "Serenity", 0),
        ("Mr. Vain (Original Radio Edit)", "Mr. Vain", 0),
        ('Rhythm Is a Dancer (7" Edit)', "The Madman's Return", 0),
        ("Come Together - Remastered 2009", "Abbey Road", 0),
        ("L'amour Toujours (Small Mix)", "L'Amour Toujour (Maxi)", 0),
        ("Toca's Miracle (2000 Radio Mix)", "Toca's Miracle", 0),
        ("Blue (Da Ba Dee)", "Europop", 0),
        ("Frog (feat. Liv Grace)", "Frog", 0),
        ("Dance The Night (From Barbie The Album)", "Barbie", 0),
        ("Super Trouper (Original Motion Picture Soundtrack)", "Mamma Mia", 0),
        ("Bailando (Extended Radio Version)", "Bailando", 1),
        ("Dreamer (Re-Original Club Mix)", "Dreamer", 1),
        ("Toca's Miracle (2008 Inpetto Radio Mix)", "Toca's Miracle", 2),
        ("Dreamer (Remix)", "Dreamer", 2),
        ("If You Wanna Party", "If You Wanna Party (Rework 2K17)", 2),
        ("Purple Rain (2015 Paisley Park Remaster)", "Purple Rain", 0),
        ("Dreamer (Re-Recorded / Remastered)", "Dreamer", 3),
        ("月光花 (原曲歌手:Janne Da Arc)", "月光花", 3),
        ("the WORLD (TV Size)", "DEATH NOTE Original Soundtrack", 4),
        ("Red Swan - TV Edit -", "Red Swan", 4),
        ("紅蓮華（TVサイズ）", "紅蓮華", 4),
        ("Song (TV on the Radio Remix)", "Song", 2),
        ("Hung Up (Live)", "Confessions Tour", 3),
    ],
)
def test_version_rank(title, album, rank):
    assert version_rank(title, album) == rank


def test_a_subtitle_is_not_a_version():
    title = "Blue (Da Ba Dee) (DJ Ponte Ice Pop Radio)"

    assert without_version(title) == "Blue (Da Ba Dee)"
    assert without_version("Mr. Vain - Radio Edit") == "Mr. Vain"
    assert without_version("(Live)") == "(Live)"
    assert has_version(title)
    assert not has_version("Blue (Da Ba Dee)")


def test_unofficial_edits():
    assert is_unofficial_edit("More Than A Woman (SG's Paradise Edit)")
    assert not is_unofficial_edit("Blue (Da Ba Dee) (Video Edit)")
    assert not is_unofficial_edit("If You Wanna Party (Aladino Radio Edit)")


def version(title, minutes, popularity):
    return {
        "title": title,
        "duration": minutes * 60,
        "rank": popularity,
        "album": {"title": "Album"},
    }


@pytest.mark.parametrize(
    ("album", "single", "expected"),
    [
        (900, 700, "Song"),
        (900, 850, "Song (Radio Edit)"),
        (600, 900, "Song (Radio Edit)"),
    ],
)
def test_the_version_that_people_know(album, single, expected):
    versions = [
        version("Song (Someone Remix)", 3, 999),
        version("Song", 6, album),
        version("Song (Radio Edit)", 4, single),
    ]

    assert min(versions, key=preference)["title"] == expected


def test_the_version_asked_for_wins():
    versions = [
        version("Song", 4, 999),
        version("Song (2008 Someone Radio Mix)", 3, 500),
        version("Song (2000 Radio Mix)", 3, 100),
    ]

    def chosen(asked):
        return min(versions, key=lambda v: preference(v, asked))["title"]

    assert chosen("Song (2000 Radio Mix)") == "Song (2000 Radio Mix)"
    assert chosen("Song (Someone Mix)") == "Song (2008 Someone Radio Mix)"
    assert chosen("Song") == "Song"


@pytest.mark.parametrize(
    ("asked", "expected"),
    [
        ("Song (Radio Edit)", "Song"),
        ("Song (Acoustic)", "Song"),
        ("Song (Live in Paris)", "Song (Live at Wembley)"),
        ("Song (Live)", "Song (Live at Wembley)"),
    ],
)
def test_a_version_that_is_missing(asked, expected):
    versions = [
        version("Song (Live at Wembley)", 4, 999),
        version("Song (Someone Edit)", 4, 800),
        version("Song", 4, 100),
    ]

    assert min(versions, key=lambda v: preference(v, asked))["title"] == expected


@pytest.mark.parametrize(
    ("title", "album", "expected"),
    [
        ("Journey through the Decade -5Key(原曲歌手: Gackt)", "Decade", True),
        ("月光花", "月光花(ガイド無しカラオケ)", True),
        ("月光花", "オルゴール J-POP HIT VOL-576", True),
        ("ピンクスパイダー （オルゴール）", "Hide", True),
        ("ROCKET DIVE Originally Performed By hide", "Hide", True),
        ("rocket dive (In the Style of Hide)", "rocket dive", True),
        ("The Boxer (as made famous by Simon & Garfunkel)", "Hits", True),
        ("The Killing Moon (Karaoke Version)", "Hits", True),
        ("Rocket Dive", "Ja,Zoo", False),
        ("Karaoke", "Thank Me Later", False),
        ("オルゴール", "Album", False),  # the song itself may be named so
    ],
)
def test_is_imitation(title, album, expected):
    assert is_imitation(title, album) is expected


def test_is_other_version():
    remix = version("Song (Someone Remix)", 4, 1)

    assert is_other_version(remix, "Song")
    assert not is_other_version(remix, "Song (Someone Remix)")
    assert is_other_version(remix, "Song (Live)")
    assert not is_other_version(version("Song (Extended Mix)", 4, 1), "Song")


def test_the_full_song_is_preferred_to_its_excerpt():
    versions = [version("Song (TV Size)", 1.5, 999), version("Song", 4, 100)]

    assert min(versions, key=preference)["title"] == "Song"
    asked = min(versions, key=lambda v: preference(v, "Song (TV Size)"))
    assert asked["title"] == "Song (TV Size)"


@pytest.mark.parametrize(
    ("title", "key", "remake"),
    [
        ("Luvstruck", "luvstruck", False),
        ("Luvstruck 2005 (Klubbheads 2005 Radio Mix)", "luvstruck", True),
        ("Luvstruck 2010 (Marco V Revixed)", "luvstruck", True),
        ("Lost In Love 2K17 (Julien Creance Radio Edit)", "lostinlove", True),
        ("Come Together - Remastered 2009", "cometogether", False),
        ("1999", "1999", False),
        ("Summer of 69", "summerof69", False),
        ("9 PM (Till I Come)", "9pm", False),
        ("9Pm (Radio Edit)", "9pm", False),
    ],
)
def test_song_key(title, key, remake):
    assert song_key(title) == key
    assert is_remake(title) is remake


def test_song_keys():
    assert song_keys("9PM (Till I Come)") == ("9pm", "9pmtillicome")
    assert song_keys("9 Pm - Till I Come") == ("9pmtillicome", "9pmtillicome")
    assert song_keys("Hit (Radio Edit)") == ("hit", "hit")
    assert song_keys("Hit (feat. Bravo)") == ("hit", "hit")


@pytest.mark.parametrize(
    ("long", "short", "expected"),
    [
        # Durations and ranks of Deezer
        (("Turn the Tide", 8, 522), ("Turn the Tide", 4.1, 393), True),
        (("Purple Rain", 8.7, 959), ('Purple Rain (7" Single Edit)', 4.1, 800), False),
        (("One", 7.4, 776), ("One", 4, 200), False),  # hardly anyone plays it
        (("One", 7.4, 776), ("One", 6, 700), False),  # hardly shorter
        (("One", 4.5, 776), ("One", 3, 700), False),  # not long
    ],
)
def test_is_shorter_twin(long, short, expected):
    long, short = (version(*v) | {"artist": {"id": 1}} for v in (long, short))

    assert is_shorter_twin(short, long) is expected
    assert not is_shorter_twin(short | {"artist": {"id": 2}}, long)
