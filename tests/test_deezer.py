"""Tests for Deezer metadata tools."""

from unittest.mock import AsyncMock, patch

import pytest

from groove_mcp.deezer import (
    DEEZER_CACHE_TTL,
    DeezerAlbum,
    DeezerAPIError,
    DeezerArtist,
    DeezerTrack,
    get_album,
    get_album_overview,
    get_album_tracks,
    get_artist,
    get_artist_overview,
    get_artist_related,
    get_chart,
    get_public,
    get_track,
    get_track_data,
    get_track_overview,
    search,
    search_data,
)


@pytest.fixture(autouse=True)
def disable_cache(monkeypatch):
    monkeypatch.setattr("groove_mcp.deezer.settings.cache_enabled", False)


@pytest.fixture
def mock_httpx():
    with patch("groove_mcp.deezer.httpx.AsyncClient") as mock:
        client = AsyncMock()
        mock.return_value.__aenter__.return_value = client
        yield client


def mock_json(mock_httpx, payload, *, is_redirect=False, status_code=200):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: payload,
        raise_for_status=lambda: None,
        is_redirect=is_redirect,
        status_code=status_code,
    )


async def test_search_tracks(mock_httpx):
    mock_json(
        mock_httpx,
        {
            "data": [
                {"id": 1, "title": "Song A", "artist": {"name": "Artist"}},
                {"id": 2, "title": "Song B", "artist": {"name": "Artist"}},
            ],
            "total": 2,
        },
    )

    result = await search("test query", "track", 10)
    assert result.total == 2
    assert len(result.data) == 2


async def test_get_track(mock_httpx):
    mock_json(
        mock_httpx,
        {
            "id": 3135556,
            "title": "Harder, Better, Faster, Stronger",
            "duration": 224,
            "bpm": 123.4,
            "isrc": "GBAES0600026",
            "artist": {"id": 27, "name": "Daft Punk"},
            "album": {"id": 302127, "title": "Discovery"},
        },
    )

    track = await get_track(3135556)
    assert isinstance(track, DeezerTrack)
    assert track.title == "Harder, Better, Faster, Stronger"
    assert track.bpm == 123.4
    assert track.isrc == "GBAES0600026"


async def test_get_album(mock_httpx):
    mock_json(
        mock_httpx,
        {
            "id": 302127,
            "title": "Discovery",
            "upc": "724384960650",
            "release_date": "2001-03-12",
            "nb_tracks": 14,
            "label": "Parlophone",
            "cover_xl": "https://example.com/cover.jpg",
            "artist": {"id": 27, "name": "Daft Punk"},
        },
    )

    album = await get_album(302127)
    assert isinstance(album, DeezerAlbum)
    assert album.title == "Discovery"
    assert album.label == "Parlophone"
    assert album.track_count == 14


async def test_get_artist(mock_httpx):
    mock_json(
        mock_httpx,
        {
            "id": 27,
            "name": "Daft Punk",
            "nb_album": 4,
            "nb_fan": 1500000,
            "picture_big": "https://example.com/artist.jpg",
        },
    )

    artist = await get_artist(27)
    assert isinstance(artist, DeezerArtist)
    assert artist.name == "Daft Punk"
    assert artist.nb_fan == 1500000


async def test_get_track_data_preserves_all_fields(mock_httpx):
    payload = {
        "id": 3135553,
        "title": "One More Time",
        "rank": 934309,
        "gain": -6.4,
        "available_countries": ["FR", "GB"],
        "contributors": [{"id": 27, "name": "Daft Punk", "role": "MainArtist"}],
        "future_field": {"preserved": True},
    }
    mock_json(mock_httpx, payload)

    result = await get_track_data(3135553)

    assert result == payload


async def test_get_artist_related_preserves_pagination(mock_httpx):
    payload = {
        "data": [{"id": 6404, "name": "Justice", "nb_fan": 824611}],
        "total": 20,
        "next": "https://api.deezer.com/artist/27/related?index=5",
    }
    mock_json(mock_httpx, payload)

    result = await get_artist_related(27, limit=5, index=10)

    assert result == payload
    mock_httpx.get.assert_awaited_once_with(
        "https://api.deezer.com/artist/27/related",
        params={"limit": 5, "index": 10},
    )


async def test_get_album_tracks_returns_raw_response(mock_httpx):
    payload = {
        "data": [{"id": 3135553, "title": "One More Time", "rank": 934309}],
        "total": 14,
        "next": "https://api.deezer.com/album/302127/tracks?index=1",
    }
    mock_json(mock_httpx, payload)

    result = await get_album_tracks(302127, limit=1)

    assert result == payload


async def test_get_chart_uses_global_endpoint(mock_httpx):
    payload = {
        "tracks": {"data": [{"id": 3135553}]},
        "albums": {"data": [{"id": 302127}]},
        "artists": {"data": [{"id": 27}]},
        "playlists": {"data": []},
        "podcasts": {"data": []},
    }
    mock_json(mock_httpx, payload)

    result = await get_chart()

    assert result == payload
    mock_httpx.get.assert_awaited_once_with("https://api.deezer.com/chart", params=None)


async def test_get_public_editorial_selection(mock_httpx):
    payload = {"data": [{"id": 302127, "type": "album"}]}
    mock_json(mock_httpx, payload)

    result = await get_public("/editorial/106/selection", {"limit": 5})

    assert result == payload
    mock_httpx.get.assert_awaited_once_with(
        "https://api.deezer.com/editorial/106/selection",
        params={"limit": 5},
    )


async def test_search_data_supports_podcasts_and_pagination(mock_httpx):
    payload = {"data": [{"id": 6125205, "title": "LEGEND"}], "total": 6}
    mock_json(mock_httpx, payload)

    result = await search_data("legend", "podcast", limit=10, index=20)

    assert result == payload
    mock_httpx.get.assert_awaited_once_with(
        "https://api.deezer.com/search/podcast",
        params={"q": "legend", "limit": 10, "index": 20},
    )


@pytest.mark.parametrize("entity", ["episode", "user", "../artist", "user/me"])
async def test_search_rejects_invalid_entities(mock_httpx, entity):
    with pytest.raises(ValueError, match="entity must be one of"):
        await search_data("test", entity)
    mock_httpx.get.assert_not_awaited()


@pytest.mark.parametrize(
    "path",
    [
        "/user/me",
        "/user/1",
        "/user/1/albums",
        "/user/1/tracks",
        "/user/1/artists",
        "/user/1/playlists",
        "/user/1/followers",
        "/user/1/followings",
        "/user/1/history",
        "/search/user",
        "/track/1/comments",
        "/album/1/comments",
        "/artist/27/related/extra",
        "https://api.deezer.com/artist/27",
        "/artist/27?access_token=fake",
        "/artist//related",
        "/podcast/1/unknown",
    ],
)
async def test_get_public_rejects_invalid_or_private_paths(mock_httpx, path):
    with pytest.raises(ValueError, match="Unsupported or non-public Deezer path"):
        await get_public(path)
    mock_httpx.get.assert_not_awaited()


@pytest.mark.parametrize(
    "params",
    [
        {"access_token": "fake"},
        {"refresh_token": "fake"},
        {"client_secret": "fake"},
        {"code": "fake"},
        {"unknown": "value"},
    ],
)
async def test_get_public_rejects_unsupported_params(mock_httpx, params):
    with pytest.raises(ValueError, match="Unsupported Deezer query parameters"):
        await get_public("/artist/27", params)
    mock_httpx.get.assert_not_awaited()


async def test_deezer_error_payload_raises(mock_httpx):
    mock_json(
        mock_httpx,
        {
            "error": {
                "type": "InvalidQueryException",
                "message": "Unknown path",
                "code": 600,
            }
        },
    )

    with pytest.raises(DeezerAPIError) as exc_info:
        await get_public("/artist/27")

    assert exc_info.value.code == 600
    assert exc_info.value.error_type == "InvalidQueryException"
    assert "Unknown path" in str(exc_info.value)


async def test_pagination_is_clamped(mock_httpx):
    mock_json(mock_httpx, {"data": [], "total": 0})

    await get_artist_related(27, limit=500, index=-2)

    mock_httpx.get.assert_awaited_once_with(
        "https://api.deezer.com/artist/27/related",
        params={"limit": 100, "index": 0},
    )


async def test_generic_pagination_is_clamped(mock_httpx):
    mock_json(mock_httpx, {"data": [], "total": 0})

    await get_public("/artist/27/related", {"limit": 500, "index": -2})

    mock_httpx.get.assert_awaited_once_with(
        "https://api.deezer.com/artist/27/related",
        params={"limit": 100, "index": 0},
    )


@pytest.mark.parametrize("params", [{"limit": "10"}, {"limit": True}, {"index": 1.5}])
async def test_generic_pagination_rejects_non_integers(mock_httpx, params):
    with pytest.raises(ValueError, match="must be an integer"):
        await get_public("/artist/27/related", params)
    mock_httpx.get.assert_not_awaited()


async def test_redirects_are_rejected(mock_httpx):
    mock_json(mock_httpx, {}, is_redirect=True, status_code=302)

    with pytest.raises(DeezerAPIError, match="redirects are not allowed"):
        await get_public("/artist/27")


async def test_cache_ttl_is_one_hour(monkeypatch):
    monkeypatch.setattr("groove_mcp.deezer.settings.cache_enabled", True)
    cached = AsyncMock(return_value={"id": 27, "name": "Daft Punk"})

    with patch("groove_mcp.deezer.cached_get", new=cached):
        result = await get_public("/artist/27")

    assert result == {"id": 27, "name": "Daft Punk"}
    assert cached.await_args.kwargs["ttl"] == DEEZER_CACHE_TTL == 3600


async def test_artist_overview_aggregates_selected_resources():
    artist = AsyncMock(return_value={"id": 27, "name": "Daft Punk"})
    top = AsyncMock(return_value={"data": [{"id": 1}], "total": 1})
    related = AsyncMock(return_value={"data": [{"id": 6404}], "total": 1})

    with (
        patch("groove_mcp.deezer.get_artist_data", new=artist),
        patch("groove_mcp.deezer.get_artist_top_data", new=top),
        patch("groove_mcp.deezer.get_artist_related", new=related),
    ):
        result = await get_artist_overview(
            27, include=["top", "related"], limit=5, index=2
        )

    assert result == {
        "artist": {"id": 27, "name": "Daft Punk"},
        "top": {"data": [{"id": 1}], "total": 1},
        "related": {"data": [{"id": 6404}], "total": 1},
    }
    artist.assert_awaited_once_with(27)
    top.assert_awaited_once_with(27, 5, 2)
    related.assert_awaited_once_with(27, 5, 2)


async def test_artist_overview_rejects_unknown_includes():
    with pytest.raises(ValueError, match="Unsupported overview includes"):
        await get_artist_overview(27, include=["fans"])


async def test_album_overview_aggregates_tracks_and_artist():
    album = AsyncMock(
        return_value={"id": 302127, "artist": {"id": 27, "name": "Daft Punk"}}
    )
    tracks = AsyncMock(return_value={"data": [{"id": 3135553}], "total": 1})
    artist = AsyncMock(return_value={"id": 27, "name": "Daft Punk"})

    with (
        patch("groove_mcp.deezer.get_album_data", new=album),
        patch("groove_mcp.deezer.get_album_tracks", new=tracks),
        patch("groove_mcp.deezer.get_artist_data", new=artist),
    ):
        result = await get_album_overview(302127, limit=25, index=4)

    assert result == {
        "album": {"id": 302127, "artist": {"id": 27, "name": "Daft Punk"}},
        "tracks": {"data": [{"id": 3135553}], "total": 1},
        "artist": {"id": 27, "name": "Daft Punk"},
    }
    tracks.assert_awaited_once_with(302127, 25, 4)
    artist.assert_awaited_once_with(27)


async def test_track_overview_aggregates_album_and_artist():
    track = AsyncMock(
        return_value={
            "id": 3135553,
            "album": {"id": 302127},
            "artist": {"id": 27},
        }
    )
    album = AsyncMock(return_value={"id": 302127, "title": "Discovery"})
    artist = AsyncMock(return_value={"id": 27, "name": "Daft Punk"})

    with (
        patch("groove_mcp.deezer.get_track_data", new=track),
        patch("groove_mcp.deezer.get_album_data", new=album),
        patch("groove_mcp.deezer.get_artist_data", new=artist),
    ):
        result = await get_track_overview(3135553)

    assert result == {
        "track": {
            "id": 3135553,
            "album": {"id": 302127},
            "artist": {"id": 27},
        },
        "album": {"id": 302127, "title": "Discovery"},
        "artist": {"id": 27, "name": "Daft Punk"},
    }
    album.assert_awaited_once_with(302127)
    artist.assert_awaited_once_with(27)


async def test_track_overview_handles_missing_relations():
    track = AsyncMock(return_value={"id": 1, "title": "Unknown"})

    with patch("groove_mcp.deezer.get_track_data", new=track):
        result = await get_track_overview(1)

    assert result == {
        "track": {"id": 1, "title": "Unknown"},
        "album": None,
        "artist": None,
    }
