"""Tests for Genius metadata tools, on recorded responses (lyrics removed)."""

import pytest

from groove_mcp import genius
from groove_mcp.config import settings
from groove_mcp.errors import ConfigurationError, GrooveError

from .conftest import load

API = "https://api.genius.com"


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setattr(settings, "genius_access_token", "tok")


async def test_search_songs(api, token):
    api.add(f"{API}/search", load("genius_search"))

    songs = await genius.search_songs("Daft Punk One More Time", 5)

    assert songs[0].title == "One More Time"
    assert songs[0].primary_artist.name == "Daft Punk"
    assert songs[0].featured_artists == ["Romanthony"]
    assert api.params() == {"q": "Daft Punk One More Time", "per_page": "5"}
    assert api.requests[0].headers["Authorization"] == "Bearer tok"


def hit(artist, title, year):
    date = year and {"year": year, "month": 1, "day": 1}
    return {
        "result": {
            "title": title,
            "primary_artist": {"name": artist},
            "release_date_components": date,
        }
    }


async def test_release_years(api, token):
    api.add(f"{API}/search", {"response": {"hits": [
        hit("Possessed", "The Exorcist (Live)", 1984),
        hit("Possessed", "The Exorcist", 1985),
        hit("Possessed", "The Exorcist (Demo)", None),
        hit("Tribute Band", "The Exorcist", 1973),
        hit("Possessed", "Pentagram", 1984),
    ]}})  # fmt: skip
    # The page of the song has no date: that of the live version is not used instead.
    api.add(f"{API}/search", {"response": {"hits": [
        hit("Destruction", "Mad Butcher", None),
        hit("Destruction", "Mad Butcher (Live)", 2021),
    ]}})  # fmt: skip
    songs = [("Possessed", "The Exorcist (Remastered)"), ("Destruction", "Mad Butcher")]

    first = await genius.get_release_years(songs)
    second = await genius.get_release_years(songs)

    assert first == second == {songs[0]: 1985, songs[1]: None}
    assert [r.url.params["q"] for r in api.requests] == [
        "Possessed The Exorcist",
        "Destruction Mad Butcher",
    ]


async def test_release_years_are_optional(api, monkeypatch):
    assert await genius.get_release_years([("Artist", "Song")]) == {}
    api.assert_not_called()

    monkeypatch.setattr(settings, "genius_access_token", "expired")
    api.add(f"{API}/search", status=401)
    assert await genius.get_release_years([("Artist", "Song")]) == {}


async def test_get_song(api, token):
    api.add(f"{API}/songs/71255", load("genius_song"))

    song = await genius.get_song(71255)

    assert song.full_title == "One More Time by Daft Punk (Ft. Romanthony)"
    assert song.album.name == "Discovery"
    assert song.release_date == "2000-11-13"
    assert isinstance(song.description, str)
    assert song.featured_artists == ["Romanthony"]
    assert "Thomas Bangalter" in song.writers
    assert "Thomas Bangalter" in song.credits["Drums"]
    assert api.params() == {"text_format": "plain"}


async def test_song_relationships(api, token):
    api.add(f"{API}/songs/71255", load("genius_song"))

    relationships = (await genius.get_song(71255)).relationships

    samples = relationships["samples"]
    assert samples["count"] == 1
    assert samples["songs"][0]["title"] == "More Spell On You by Eddie Johns"
    assert "covered_by" in relationships
    assert "cover_of" not in relationships  # empty


async def test_annotations_come_from_referents(api, token):
    api.add(f"{API}/referents", load("genius_referents"))

    annotations = await genius.get_song_annotations(71255, 5)

    assert annotations[0].fragment == "(lyrics)"
    assert annotations[0].body == "(explanation)"
    assert annotations[0].votes_total > 0
    assert api.params() == {
        "song_id": "71255",
        "text_format": "plain",
        "per_page": "5",
    }


async def test_get_artist(api, token):
    api.add(f"{API}/artists/13585", load("genius_artist"))

    artist = await genius.get_artist(13585)

    assert artist.name == "Daft Punk"
    assert artist.instagram == artist.twitter == "daftpunk"
    assert isinstance(artist.description, str)


async def test_get_artist_songs(api, token):
    api.add(f"{API}/artists/13585/songs", load("genius_artist_songs"))

    songs = await genius.get_artist_songs(13585, 2)

    assert [s.title for s in songs] == ["Starboy", "Get Lucky"]


async def test_api_errors(api, token):
    api.add(f"{API}/songs/1", {"meta": {"status": 403, "message": "Nope"}})

    with pytest.raises(GrooveError, match="Nope"):
        await genius.get_song(1)


async def test_missing_token(api):
    with pytest.raises(ConfigurationError, match="GENIUS_ACCESS_TOKEN"):
        await genius.search_songs("x")
    api.assert_not_called()


async def test_find_artist_by_one_of_its_names(api, token):
    names = ["Genius Translations", "愛探眼影 (Aisagasu Eye Shadow)"]
    hits = [
        {"result": {"id": i, "title": "x", "primary_artist": {"id": i, "name": n}}}
        for i, n in enumerate(names)
    ]
    api.add(f"{API}/search", {"response": {"hits": hits}})
    api.add(f"{API}/artists/1", {"response": {"artist": {
        "id": 1, "name": names[1], "description": {"plain": "?"},
    }}})  # fmt: skip

    artist = await genius.find_artist(["aisagasu eye shadow"])

    assert artist.id == 1
    assert artist.description is None  # "?" means that there is none
    with pytest.raises(GrooveError, match="No Genius artist"):
        await genius.find_artist(["Someone Else"])
