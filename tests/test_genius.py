"""Tests for Genius metadata tools.

These payloads follow the documentation: no token was available to record any.
"""

import pytest

from groove_mcp import genius
from groove_mcp.config import settings
from groove_mcp.errors import ConfigurationError, GrooveError

API = "https://api.genius.com"
SONG = {
    "id": 1,
    "title": "One More Time",
    "full_title": "One More Time by Daft Punk",
    "artist_names": "Daft Punk",
    "url": "https://genius.com/daft-punk-one-more-time-lyrics",
    "lyrics_state": "complete",
    "annotation_count": 42,
    "primary_artist": {"id": 100, "name": "Daft Punk", "image_url": "https://x"},
    "album": {"id": 50, "name": "Discovery"},
    "description": {"plain": "Opening track"},
}


def response(**content):
    return {"meta": {"status": 200}, "response": content}


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setattr(settings, "genius_access_token", "tok")


async def test_search_songs(api, token):
    api.add(f"{API}/search", response(hits=[{"result": SONG}]))

    songs = await genius.search_songs("Daft Punk One More Time", 5)

    assert songs[0].title == "One More Time"
    assert songs[0].primary_artist.name == "Daft Punk"
    assert api.requests[0].headers["Authorization"] == "Bearer tok"


async def test_get_song(api, token):
    api.add(f"{API}/songs/1", response(song=SONG))

    song = await genius.get_song(1)

    assert song.annotation_count == 42
    assert song.album.name == "Discovery"
    assert song.description == "Opening track"
    assert api.params() == {"text_format": "plain"}


async def test_annotations_come_from_referents(api, token):
    referent = {
        "fragment": "One more time",
        "annotations": [{"id": 7, "body": {"plain": "A chorus"}, "votes_total": 3}],
    }
    api.add(f"{API}/referents", response(referents=[referent]))

    annotations = await genius.get_song_annotations(1)

    assert annotations[0].fragment == "One more time"
    assert annotations[0].body == "A chorus"
    assert api.params()["song_id"] == "1"


async def test_get_artist(api, token):
    artist = {
        "id": 100,
        "name": "Daft Punk",
        "followers_count": 500000,
        "is_verified": True,
        "description": {"plain": "French duo"},
        "instagram_name": "daftpunk",
    }
    api.add(f"{API}/artists/100", response(artist=artist))

    result = await genius.get_artist(100)

    assert result.is_verified is True
    assert result.description == "French duo"
    assert result.instagram == "daftpunk"


async def test_get_artist_songs(api, token):
    api.add(f"{API}/artists/100/songs", response(songs=[SONG]))

    assert len(await genius.get_artist_songs(100)) == 1


async def test_api_errors(api, token):
    api.add(f"{API}/songs/1", {"meta": {"status": 403, "message": "Nope"}})

    with pytest.raises(GrooveError, match="Nope"):
        await genius.get_song(1)


async def test_missing_token(api):
    with pytest.raises(ConfigurationError, match="GENIUS_ACCESS_TOKEN"):
        await genius.search_songs("x")
    api.assert_not_called()
