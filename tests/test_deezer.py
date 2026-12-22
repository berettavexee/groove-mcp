"""Tests for Deezer metadata tools."""

from unittest.mock import AsyncMock, patch

import pytest

from groove_mcp.deezer import (
    DeezerAlbum,
    DeezerArtist,
    DeezerTrack,
    get_album,
    get_artist,
    get_track,
    search,
)


@pytest.fixture
def mock_httpx():
    with patch("groove_mcp.deezer.httpx.AsyncClient") as mock:
        client = AsyncMock()
        mock.return_value.__aenter__.return_value = client
        yield client


async def test_search_tracks(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "data": [
                {"id": 1, "title": "Song A", "artist": {"name": "Artist"}},
                {"id": 2, "title": "Song B", "artist": {"name": "Artist"}},
            ],
            "total": 2,
        },
        raise_for_status=lambda: None,
    )

    result = await search("test query", "track", 10)
    assert result.total == 2
    assert len(result.data) == 2


async def test_get_track(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "id": 3135556,
            "title": "Harder, Better, Faster, Stronger",
            "duration": 224,
            "bpm": 123.4,
            "isrc": "GBAES0600026",
            "artist": {"id": 27, "name": "Daft Punk"},
            "album": {"id": 302127, "title": "Discovery"},
        },
        raise_for_status=lambda: None,
    )

    track = await get_track(3135556)
    assert isinstance(track, DeezerTrack)
    assert track.title == "Harder, Better, Faster, Stronger"
    assert track.bpm == 123.4
    assert track.isrc == "GBAES0600026"


async def test_get_album(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "id": 302127,
            "title": "Discovery",
            "upc": "724384960650",
            "release_date": "2001-03-12",
            "nb_tracks": 14,
            "label": "Parlophone",
            "cover_xl": "https://example.com/cover.jpg",
            "artist": {"id": 27, "name": "Daft Punk"},
        },
        raise_for_status=lambda: None,
    )

    album = await get_album(302127)
    assert isinstance(album, DeezerAlbum)
    assert album.title == "Discovery"
    assert album.label == "Parlophone"


async def test_get_artist(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "id": 27,
            "name": "Daft Punk",
            "nb_album": 4,
            "nb_fan": 1500000,
            "picture_big": "https://example.com/artist.jpg",
        },
        raise_for_status=lambda: None,
    )

    artist = await get_artist(27)
    assert isinstance(artist, DeezerArtist)
    assert artist.name == "Daft Punk"
    assert artist.nb_fan == 1500000
