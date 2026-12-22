"""Tests for LRCLIB lyrics tools."""

from unittest.mock import AsyncMock, patch

import pytest

from groove_mcp.lrclib import (
    LRCLIBTrack,
    get_lyrics,
    search_lyrics,
)


@pytest.fixture
def mock_httpx():
    with patch("groove_mcp.lrclib.httpx.AsyncClient") as mock:
        client = AsyncMock()
        mock.return_value.__aenter__.return_value = client
        yield client


async def test_search_lyrics(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: [
            {
                "id": 1,
                "name": "One More Time",
                "artistName": "Daft Punk",
                "albumName": "Discovery",
                "duration": 320,
                "instrumental": False,
                "plainLyrics": "One more time...",
                "syncedLyrics": "[00:00.00] One more time...",
            },
        ],
        raise_for_status=lambda: None,
    )

    tracks = await search_lyrics("One More Time", "Daft Punk")
    assert len(tracks) == 1
    assert isinstance(tracks[0], LRCLIBTrack)
    assert tracks[0].name == "One More Time"
    assert tracks[0].plain_lyrics == "One more time..."


async def test_get_lyrics(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "id": 1,
            "name": "One More Time",
            "artistName": "Daft Punk",
            "albumName": "Discovery",
            "duration": 320,
            "instrumental": False,
            "plainLyrics": "One more time...\nWe're gonna celebrate...",
            "syncedLyrics": "[00:00.00] One more time...\n[00:05.00] We're gonna celebrate...",
        },
        raise_for_status=lambda: None,
    )

    track = await get_lyrics("One More Time", "Daft Punk", "Discovery", 320)
    assert track is not None
    assert isinstance(track, LRCLIBTrack)
    assert track.synced_lyrics is not None
    assert "[00:00.00]" in track.synced_lyrics


async def test_get_lyrics_not_found(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {},
        raise_for_status=lambda: None,
    )

    track = await get_lyrics("Nonexistent Song", "Unknown Artist")
    assert track is None
