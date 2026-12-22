"""Tests for ListenBrainz metadata tools."""

from unittest.mock import AsyncMock, patch

import pytest

from groove_mcp.listenbrainz import (
    ListenBrainzArtistStat,
    ListenBrainzUserStats,
    get_sitewide_top_artists,
    get_user_stats,
    get_user_top_artists,
)


@pytest.fixture
def mock_httpx():
    with patch("groove_mcp.listenbrainz.httpx.AsyncClient") as mock:
        client = AsyncMock()
        mock.return_value.__aenter__.return_value = client
        yield client


async def test_get_user_stats(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "payload": {
                "user_id": "testuser",
                "total_listen_count": 50000,
                "total_artists": 500,
                "total_releases": 1200,
                "total_recordings": 8000,
            }
        },
        raise_for_status=lambda: None,
    )

    stats = await get_user_stats("testuser")
    assert isinstance(stats, ListenBrainzUserStats)
    assert stats.user_id == "testuser"
    assert stats.total_listen_count == 50000


async def test_get_user_top_artists(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "payload": {
                "artists": [
                    {
                        "artist_name": "Daft Punk",
                        "artist_mbids": ["artist-123"],
                        "listen_count": 5000,
                    },
                    {
                        "artist_name": "Justice",
                        "artist_mbids": ["artist-456"],
                        "listen_count": 3000,
                    },
                ]
            }
        },
        raise_for_status=lambda: None,
    )

    artists = await get_user_top_artists("testuser", 10)
    assert len(artists) == 2
    assert isinstance(artists[0], ListenBrainzArtistStat)
    assert artists[0].artist_name == "Daft Punk"
    assert artists[0].listen_count == 5000


async def test_get_sitewide_top_artists(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "payload": {
                "artists": [
                    {
                        "artist_name": "Taylor Swift",
                        "listen_count": 100000,
                    },
                ]
            }
        },
        raise_for_status=lambda: None,
    )

    artists = await get_sitewide_top_artists(10)
    assert len(artists) == 1
    assert artists[0].artist_name == "Taylor Swift"
