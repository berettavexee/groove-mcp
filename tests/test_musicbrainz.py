"""Tests for MusicBrainz metadata tools."""

from unittest.mock import AsyncMock, patch

import pytest

from groove_mcp.musicbrainz import (
    MusicBrainzArtist,
    MusicBrainzRecording,
    MusicBrainzRelease,
    get_artist,
    get_recording,
    get_release,
    search_artists,
    search_recordings,
)


@pytest.fixture
def mock_httpx():
    with patch("groove_mcp.musicbrainz.httpx.AsyncClient") as mock:
        client = AsyncMock()
        mock.return_value.__aenter__.return_value = client
        yield client


async def test_search_recordings(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "count": 2,
            "offset": 0,
            "recordings": [
                {"id": "abc-123", "title": "One More Time"},
                {"id": "def-456", "title": "Around the World"},
            ],
        },
        raise_for_status=lambda: None,
    )

    result = await search_recordings('recording:"One More Time"', 10)
    assert result.count == 2
    assert len(result.recordings) == 2


async def test_get_recording(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "id": "abc-123",
            "title": "One More Time",
            "length": 320000,
            "isrcs": ["GBDUW0000053"],
            "artist-credit": [{"name": "Daft Punk", "artist": {"id": "artist-123"}}],
        },
        raise_for_status=lambda: None,
    )

    recording = await get_recording("abc-123", inc=["artists", "isrcs"])
    assert isinstance(recording, MusicBrainzRecording)
    assert recording.title == "One More Time"
    assert recording.isrcs == ["GBDUW0000053"]
    assert recording.artist_credit is not None
    assert recording.artist_credit[0]["name"] == "Daft Punk"


async def test_get_release(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "id": "rel-123",
            "title": "Discovery",
            "date": "2001-03-12",
            "country": "GB",
            "status": "Official",
            "barcode": "724384960650",
        },
        raise_for_status=lambda: None,
    )

    release = await get_release("rel-123")
    assert isinstance(release, MusicBrainzRelease)
    assert release.title == "Discovery"
    assert release.barcode == "724384960650"


async def test_get_artist(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "id": "artist-123",
            "name": "Daft Punk",
            "sort-name": "Daft Punk",
            "type": "Group",
            "country": "FR",
            "life-span": {"begin": "1993", "end": "2021"},
        },
        raise_for_status=lambda: None,
    )

    artist = await get_artist("artist-123")
    assert isinstance(artist, MusicBrainzArtist)
    assert artist.name == "Daft Punk"
    assert artist.type == "Group"
    assert artist.sort_name == "Daft Punk"
    assert artist.life_span == {"begin": "1993", "end": "2021"}


async def test_search_artists(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "count": 1,
            "offset": 0,
            "artists": [{"id": "artist-123", "name": "Daft Punk"}],
        },
        raise_for_status=lambda: None,
    )

    result = await search_artists("Daft Punk", 5)
    assert result.count == 1
