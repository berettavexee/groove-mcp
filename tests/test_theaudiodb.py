"""Tests for TheAudioDB metadata tools, on recorded responses."""

from groove_mcp import theaudiodb as adb
from groove_mcp.config import settings

from .conftest import load

API = "https://www.theaudiodb.com/api/v1/json/123"


async def test_search_artists(api):
    api.add(f"{API}/search.php", load("theaudiodb_artist"))

    artists = await adb.search_artists("Daft Punk")

    assert artists[0].str_artist == "Daft Punk"
    assert artists[0].str_musicbrainz_id == "056e4f3e-d505-4dad-8ec1-d04f521cbb56"
    assert artists[0].str_biography_en  # sent as "strBiography"
    assert artists[0].str_biography_fr.startswith("Daft Punk est")


async def test_special_characters_are_escaped(api):
    api.add(f"{API}/search.php", {"artists": None})

    assert await adb.search_artists("Simon & Garfunkel") == []
    assert api.params() == {"s": "Simon & Garfunkel"}


async def test_get_artist(api):
    api.add(f"{API}/artist.php", load("theaudiodb_artist"))

    artist = await adb.get_artist("111492")

    assert artist.int_formed_year == "1992"
    assert api.params() == {"i": "111492"}


async def test_albums(api):
    api.add(f"{API}/searchalbum.php", load("theaudiodb_albums"))
    api.add(f"{API}/album.php", load("theaudiodb_albums"))

    albums = await adb.search_albums("Homework", "Daft Punk")

    assert albums[0].str_album == "Homework"
    assert albums[0].int_year_released == "1997"
    assert api.params() == {"s": "Daft Punk", "a": "Homework"}
    assert await adb.get_artist_albums("111492") == albums


async def test_tracks_have_audio_features(api):
    api.add(f"{API}/track.php", load("theaudiodb_tracks"))
    api.add(f"{API}/searchtrack.php", load("theaudiodb_tracks"))

    track = (await adb.get_album_tracks("2118654"))[0]

    assert track.str_track == "One More Time"
    assert track.int_tempo
    assert track.str_key
    assert (await adb.search_tracks("One More Time", "Daft Punk"))[0] == track


async def test_empty_body_means_no_result(api):
    api.add(f"{API}/searchtrack.php", content=b"")

    assert await adb.search_tracks("x", "y") == []


async def test_artist_videos(api):
    api.add(f"{API}/mvid.php", load("theaudiodb_videos"))

    videos = await adb.get_artist_videos("111492")

    assert videos[0]["track"] == "Instant Crush"
    assert "youtube" in videos[0]["video_url"]


async def test_personal_key(api, monkeypatch):
    monkeypatch.setattr(settings, "theaudiodb_api_key", "mine")
    api.add("https://www.theaudiodb.com/api/v1/json/mine/artist.php", {"artists": None})

    assert await adb.get_artist("1") is None
