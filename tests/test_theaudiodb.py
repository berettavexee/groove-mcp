"""Tests for TheAudioDB metadata tools."""

from unittest.mock import AsyncMock, patch

import pytest

from groove_mcp.theaudiodb import (
    AudioDBAlbum,
    AudioDBArtist,
    AudioDBTrack,
    get_album_tracks,
    get_artist,
    search_albums,
    search_artists,
    search_tracks,
)


@pytest.fixture
def mock_httpx():
    with patch("groove_mcp.theaudiodb.httpx.AsyncClient") as mock:
        client = AsyncMock()
        mock.return_value.__aenter__.return_value = client
        yield client


async def test_search_artists(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "artists": [
                {
                    "idArtist": "111",
                    "strArtist": "Daft Punk",
                    "strBiographyEN": "French electronic music duo...",
                    "strGenre": "Electronic",
                    "strCountry": "France",
                    "intFormedYear": "1993",
                    "strArtistThumb": "https://example.com/thumb.jpg",
                }
            ]
        },
        raise_for_status=lambda: None,
    )

    artists = await search_artists("Daft Punk")
    assert len(artists) == 1
    assert isinstance(artists[0], AudioDBArtist)
    assert artists[0].str_artist == "Daft Punk"
    assert artists[0].str_genre == "Electronic"


async def test_get_artist(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "artists": [
                {
                    "idArtist": "111",
                    "strArtist": "Daft Punk",
                    "strBiographyEN": "French electronic music duo formed in 1993...",
                    "strGenre": "Electronic",
                    "strStyle": "House, French House",
                    "strCountry": "France",
                    "intFormedYear": "1993",
                    "intMembers": "2",
                }
            ]
        },
        raise_for_status=lambda: None,
    )

    artist = await get_artist("111")
    assert artist is not None
    assert isinstance(artist, AudioDBArtist)
    assert artist.str_artist == "Daft Punk"
    assert artist.int_members == "2"


async def test_search_albums(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "album": [
                {
                    "idAlbum": "200",
                    "strAlbum": "Discovery",
                    "strArtist": "Daft Punk",
                    "intYearReleased": "2001",
                    "strGenre": "Electronic",
                    "strLabel": "Parlophone",
                    "strAlbumThumb": "https://example.com/album.jpg",
                }
            ]
        },
        raise_for_status=lambda: None,
    )

    albums = await search_albums("Discovery", "Daft Punk")
    assert len(albums) == 1
    assert isinstance(albums[0], AudioDBAlbum)
    assert albums[0].str_album == "Discovery"
    assert albums[0].int_year_released == "2001"


async def test_get_album_tracks(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "track": [
                {
                    "idTrack": "300",
                    "strTrack": "One More Time",
                    "strAlbum": "Discovery",
                    "strArtist": "Daft Punk",
                    "intTrackNumber": "1",
                    "intDuration": "320000",
                    "strMusicVid": "https://youtube.com/watch?v=xxx",
                },
                {
                    "idTrack": "301",
                    "strTrack": "Aerodynamic",
                    "strAlbum": "Discovery",
                    "strArtist": "Daft Punk",
                    "intTrackNumber": "2",
                    "intDuration": "210000",
                },
            ]
        },
        raise_for_status=lambda: None,
    )

    tracks = await get_album_tracks("200")
    assert len(tracks) == 2
    assert isinstance(tracks[0], AudioDBTrack)
    assert tracks[0].str_track == "One More Time"


async def test_search_tracks(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "track": [
                {
                    "idTrack": "300",
                    "strTrack": "One More Time",
                    "strArtist": "Daft Punk",
                    "strAlbum": "Discovery",
                }
            ]
        },
        raise_for_status=lambda: None,
    )

    tracks = await search_tracks("One More Time", "Daft Punk")
    assert len(tracks) == 1
    assert tracks[0].str_track == "One More Time"
