"""Tests for Last.fm metadata tools."""

from unittest.mock import AsyncMock, patch

import pytest

from groove_mcp.lastfm import (
    LastfmArtist,
    LastfmTrack,
    get_artist_info,
    get_track_info,
)


@pytest.fixture
def mock_settings():
    with patch("groove_mcp.lastfm.settings") as mock:
        mock.lastfm_api_key = "test_api_key"
        yield mock


@pytest.fixture
def mock_httpx():
    with patch("groove_mcp.lastfm.httpx.AsyncClient") as mock:
        client = AsyncMock()
        mock.return_value.__aenter__.return_value = client
        yield client


async def test_get_track_info(mock_settings, mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "track": {
                "name": "Harder, Better, Faster, Stronger",
                "mbid": "abc123",
                "url": "https://last.fm/track",
                "listeners": "50000",
                "playcount": "200000",
                "artist": {"name": "Daft Punk"},
                "toptags": {"tag": [{"name": "electronic"}, {"name": "french"}]},
            }
        },
        raise_for_status=lambda: None,
    )

    track = await get_track_info("Daft Punk", "Harder, Better, Faster, Stronger")
    assert isinstance(track, LastfmTrack)
    assert track.name == "Harder, Better, Faster, Stronger"


async def test_get_artist_info(mock_settings, mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "artist": {
                "name": "Daft Punk",
                "mbid": "abc123",
                "url": "https://last.fm/artist",
                "listeners": "2000000",
                "playcount": "50000000",
                "bio": {"summary": "French electronic duo..."},
                "tags": {"tag": [{"name": "electronic"}]},
            }
        },
        raise_for_status=lambda: None,
    )

    artist = await get_artist_info("Daft Punk")
    assert isinstance(artist, LastfmArtist)
    assert artist.name == "Daft Punk"


async def test_missing_api_key_raises(mock_httpx):
    with patch("groove_mcp.lastfm.settings") as mock:
        mock.lastfm_api_key = ""
        with pytest.raises(ValueError, match="LASTFM_API_KEY"):
            await get_track_info("Artist", "Track")
