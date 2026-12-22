"""Tests for Genius metadata tools."""

from unittest.mock import AsyncMock, patch

import pytest

from groove_mcp.genius import (
    GeniusArtist,
    GeniusSong,
    get_artist,
    get_song,
    search_songs,
)


@pytest.fixture
def mock_httpx():
    with patch("groove_mcp.genius.httpx.AsyncClient") as mock:
        client = AsyncMock()
        mock.return_value.__aenter__.return_value = client
        yield client


async def test_search_songs(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "meta": {"status": 200},
            "response": {
                "hits": [
                    {
                        "result": {
                            "id": 1,
                            "title": "One More Time",
                            "full_title": "One More Time by Daft Punk",
                            "artist_names": "Daft Punk",
                            "url": "https://genius.com/daft-punk-one-more-time-lyrics",
                            "lyrics_state": "complete",
                            "primary_artist": {"id": 100, "name": "Daft Punk"},
                        }
                    },
                ]
            },
        },
        raise_for_status=lambda: None,
    )

    songs = await search_songs("Daft Punk One More Time", 5)
    assert len(songs) == 1
    assert isinstance(songs[0], GeniusSong)
    assert songs[0].title == "One More Time"
    assert songs[0].lyrics_state == "complete"


async def test_get_song(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "meta": {"status": 200},
            "response": {
                "song": {
                    "id": 1,
                    "title": "One More Time",
                    "artist_names": "Daft Punk",
                    "album": {"id": 50, "name": "Discovery"},
                    "release_date_for_display": "March 12, 2001",
                    "annotation_count": 42,
                }
            },
        },
        raise_for_status=lambda: None,
    )

    song = await get_song(1)
    assert isinstance(song, GeniusSong)
    assert song.title == "One More Time"
    assert song.annotation_count == 42


async def test_get_artist(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "meta": {"status": 200},
            "response": {
                "artist": {
                    "id": 100,
                    "name": "Daft Punk",
                    "url": "https://genius.com/artists/daft-punk",
                    "followers_count": 500000,
                    "is_verified": True,
                }
            },
        },
        raise_for_status=lambda: None,
    )

    artist = await get_artist(100)
    assert isinstance(artist, GeniusArtist)
    assert artist.name == "Daft Punk"
    assert artist.is_verified is True
