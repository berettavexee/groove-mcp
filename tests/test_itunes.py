"""Tests for iTunes Search API tools."""

from unittest.mock import AsyncMock, patch

import pytest

from groove_mcp.itunes import (
    ITunesAlbum,
    ITunesArtist,
    ITunesTrack,
    get_album_tracks,
    search_albums,
    search_artists,
    search_tracks,
)


@pytest.fixture
def mock_httpx():
    with patch("groove_mcp.itunes.httpx.AsyncClient") as mock:
        client = AsyncMock()
        mock.return_value.__aenter__.return_value = client
        yield client


async def test_search_tracks(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "resultCount": 2,
            "results": [
                {
                    "trackId": 1,
                    "trackName": "One More Time",
                    "artistName": "Daft Punk",
                    "collectionName": "Discovery",
                    "primaryGenreName": "Dance",
                    "trackTimeMillis": 320000,
                    "previewUrl": "https://example.com/preview.m4a",
                },
                {
                    "trackId": 2,
                    "trackName": "Around the World",
                    "artistName": "Daft Punk",
                    "collectionName": "Homework",
                },
            ],
        },
        raise_for_status=lambda: None,
    )

    tracks = await search_tracks("Daft Punk", 10)
    assert len(tracks) == 2
    assert isinstance(tracks[0], ITunesTrack)
    assert tracks[0].track_name == "One More Time"
    assert tracks[0].primary_genre_name == "Dance"


async def test_search_albums(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "resultCount": 1,
            "results": [
                {
                    "collectionId": 100,
                    "collectionName": "Discovery",
                    "artistName": "Daft Punk",
                    "trackCount": 14,
                    "copyright": "℗ 2001 Parlophone",
                    "primaryGenreName": "Dance",
                    "releaseDate": "2001-03-12T00:00:00Z",
                }
            ],
        },
        raise_for_status=lambda: None,
    )

    albums = await search_albums("Discovery Daft Punk", 5)
    assert len(albums) == 1
    assert isinstance(albums[0], ITunesAlbum)
    assert albums[0].collection_name == "Discovery"
    assert albums[0].track_count == 14


async def test_search_artists(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "resultCount": 1,
            "results": [
                {
                    "artistId": 500,
                    "artistName": "Daft Punk",
                    "primaryGenreName": "Dance",
                    "artistLinkUrl": "https://music.apple.com/artist/500",
                }
            ],
        },
        raise_for_status=lambda: None,
    )

    artists = await search_artists("Daft Punk", 5)
    assert len(artists) == 1
    assert isinstance(artists[0], ITunesArtist)
    assert artists[0].artist_name == "Daft Punk"


async def test_get_album_tracks(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "resultCount": 3,
            "results": [
                {
                    "collectionId": 100,
                    "collectionName": "Discovery",
                    "wrapperType": "collection",
                },
                {"trackId": 1, "trackName": "One More Time", "artistName": "Daft Punk"},
                {"trackId": 2, "trackName": "Aerodynamic", "artistName": "Daft Punk"},
            ],
        },
        raise_for_status=lambda: None,
    )

    tracks = await get_album_tracks(100)
    assert len(tracks) == 2  # Collection wrapper is filtered out
    assert tracks[0].track_name == "One More Time"
