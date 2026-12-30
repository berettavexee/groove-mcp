"""Tests for Deezer metadata tools."""

from unittest.mock import AsyncMock, patch

import pytest

from groove_mcp.cache import get_cache
from groove_mcp.deezer import (
    DEEZER_CACHE_TTL,
    EMPTY_CACHE_TTL,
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
    get_identities,
    get_public,
    get_track,
    get_track_by_isrc,
    get_track_data,
    get_track_overview,
    search,
    search_data,
    slim,
)
from groove_mcp.errors import GrooveError

from .conftest import load


def mock_json(api, payload, *, status_code=200):
    api.add("*", payload, status=status_code)


async def test_search_tracks(api):
    mock_json(
        api,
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


async def test_get_track(api):
    mock_json(
        api,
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


async def test_get_album(api):
    mock_json(
        api,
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


async def test_get_artist(api):
    mock_json(
        api,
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


async def test_get_track_data_preserves_all_fields(api):
    payload = {
        "id": 3135553,
        "title": "One More Time",
        "rank": 934309,
        "gain": -6.4,
        "available_countries": ["FR", "GB"],
        "contributors": [{"id": 27, "name": "Daft Punk", "role": "MainArtist"}],
        "future_field": {"preserved": True},
    }
    mock_json(api, payload)

    result = await get_track_data(3135553)

    assert result == payload


async def test_get_artist_related_preserves_pagination(api):
    payload = {
        "data": [{"id": 6404, "name": "Justice", "nb_fan": 824611}],
        "total": 20,
        "next": "https://api.deezer.com/artist/27/related?index=5",
    }
    mock_json(api, payload)

    result = await get_artist_related(27, limit=5, index=10)

    assert result == payload
    api.assert_called_once_with(
        "https://api.deezer.com/artist/27/related",
        params={"limit": 5, "index": 10},
    )


async def test_get_album_tracks_returns_raw_response(api):
    payload = {
        "data": [{"id": 3135553, "title": "One More Time", "rank": 934309}],
        "total": 14,
        "next": "https://api.deezer.com/album/302127/tracks?index=1",
    }
    mock_json(api, payload)

    result = await get_album_tracks(302127, limit=1)

    assert result == payload


async def test_get_chart_uses_global_endpoint(api):
    payload = {
        "tracks": {"data": [{"id": 3135553}]},
        "albums": {"data": [{"id": 302127}]},
        "artists": {"data": [{"id": 27}]},
        "playlists": {"data": []},
        "podcasts": {"data": []},
    }
    mock_json(api, payload)

    result = await get_chart()

    assert result == payload
    api.assert_called_once_with("https://api.deezer.com/chart", params=None)


async def test_get_public_editorial_selection(api):
    payload = {"data": [{"id": 302127, "type": "album"}]}
    mock_json(api, payload)

    result = await get_public("/editorial/106/selection", {"limit": 5})

    assert result == payload
    api.assert_called_once_with(
        "https://api.deezer.com/editorial/106/selection",
        params={"limit": 5},
    )


async def test_search_data_supports_podcasts_and_pagination(api):
    payload = {"data": [{"id": 6125205, "title": "LEGEND"}], "total": 6}
    mock_json(api, payload)

    result = await search_data("legend", "podcast", limit=10, index=20)

    assert result == payload
    api.assert_called_once_with(
        "https://api.deezer.com/search/podcast",
        params={"q": "legend", "limit": 10, "index": 20},
    )


@pytest.mark.parametrize("entity", ["episode", "user", "../artist", "user/me"])
async def test_search_rejects_invalid_entities(api, entity):
    with pytest.raises(ValueError, match="entity must be one of"):
        await search_data("test", entity)
    api.assert_not_called()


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
        "/track/isrc:nope",
        "/track/isrc:GBDUW0000053/x",
        "/album/upc:12",
    ],
)
async def test_get_public_rejects_invalid_or_private_paths(api, path):
    with pytest.raises(ValueError, match="Unsupported or non-public Deezer path"):
        await get_public(path)
    api.assert_not_called()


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
async def test_get_public_rejects_unsupported_params(api, params):
    with pytest.raises(ValueError, match="Unsupported Deezer query parameters"):
        await get_public("/artist/27", params)
    api.assert_not_called()


async def test_deezer_error_payload_raises(api):
    mock_json(
        api,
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


async def test_pagination_is_clamped(api):
    mock_json(api, {"data": [], "total": 0})

    await get_artist_related(27, limit=500, index=-2)

    api.assert_called_once_with(
        "https://api.deezer.com/artist/27/related",
        params={"limit": 100, "index": 0},
    )


async def test_generic_pagination_is_clamped(api):
    mock_json(api, {"data": [], "total": 0})

    await get_public("/artist/27/related", {"limit": 500, "index": -2})

    api.assert_called_once_with(
        "https://api.deezer.com/artist/27/related",
        params={"limit": 100, "index": 0},
    )


@pytest.mark.parametrize("params", [{"limit": "10"}, {"limit": True}, {"index": 1.5}])
async def test_generic_pagination_rejects_non_integers(api, params):
    with pytest.raises(ValueError, match="must be an integer"):
        await get_public("/artist/27/related", params)
    api.assert_not_called()


async def test_redirects_are_rejected(api):
    mock_json(api, {}, status_code=302)

    with pytest.raises(GrooveError, match="redirects are not allowed"):
        await get_public("/artist/27")


async def test_cache_ttl_is_one_day(api):
    # Even for an old release, which other services would keep for 30 days.
    mock_json(api, {"id": 302127, "release_date": "2001-03-07"})

    await get_public("/album/302127")

    _, created_at, expires_at = get_cache().lookup("deezer", "/album/302127")
    assert expires_at - created_at == pytest.approx(DEEZER_CACHE_TTL) == 86400


async def test_a_search_without_result_is_soon_made_again(api):
    mock_json(api, {"data": [], "total": 0})

    await get_public("/search/album", {"q": "Released today"})

    entry = get_cache().lookup("deezer", "/search/album", {"q": "Released today"})
    assert entry[2] - entry[1] == pytest.approx(EMPTY_CACHE_TTL) == 3600


@pytest.mark.parametrize(
    ("isrc", "date", "ttl"),
    [
        ("GBDUW0000059", "2001-03-07", float("inf")),
        ("", "2001-03-07", 7 * 86400),
        ("GBDUW0000059", "0000-00-00", 7 * 86400),
    ],
)
async def test_isrcs_and_dates_never_expire_once_known(api, isrc, date, ttl):
    mock_json(api, {"id": 3135556, "isrc": isrc, "release_date": date})

    await get_identities([3135556])

    _, created_at, expires_at = get_cache().lookup("deezer", "/identity/3135556")
    assert expires_at - created_at == pytest.approx(ttl)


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


async def test_track_by_isrc(api):
    api.add("https://api.deezer.com/track/isrc:GBDUW0000053", load("deezer_track"))

    track = await get_track_by_isrc("gb-duw-00-00053")

    assert track["title"] == "One More Time"


async def test_quota_errors_are_retried(api):
    quota = {"error": {"type": "Exception", "message": "Quota exceeded", "code": 4}}
    mock_json(api, quota)
    mock_json(api, {"id": 27})

    assert await get_public("/artist/27") == {"id": 27}
    assert len(api.requests) == 2


def test_slim_keeps_the_information_and_drops_the_bulk():
    raw = load("deezer_track")

    track = slim(raw)

    assert track["title"] == "One More Time"
    assert track["isrc"] == "GBDUW0000053"
    assert track["album"]["title"] == "Discovery"
    assert track["artist"]["picture_big"].startswith("https://")
    assert "available_countries" not in track
    assert "md5_image" not in track["album"]
    assert "preview" not in track
    assert "preview" in slim(raw, keep=frozenset({"preview"}))
    assert track["explicit_lyrics"] is False  # false is an information


def test_slim_shortens_the_items_of_lists():
    raw = load("deezer_track")
    guest = {
        **raw,
        "contributors": [{"id": 27, "name": "Daft Punk"}, {"id": 1, "name": "X"}],
    }
    blocked = {**raw, "readable": False, "explicit_lyrics": True}

    first, second, third = slim({"data": [raw, guest, blocked]})["data"]

    assert first["id"] == 3135553
    assert first["title"] == "One More Time"
    assert first["duration"] == 320
    assert first["artist"] == {"id": 27, "name": "Daft Punk"}
    assert first["album"] == {"id": 302127, "title": "Discovery"}
    assert not {"link", "readable", "explicit_lyrics", "title_short"} & first.keys()
    assert second["contributors"] == ["X"]
    assert third["readable"] is False
    assert third["explicit_lyrics"] is True


def test_slim_gives_the_next_index_instead_of_a_url():
    page = {"data": [], "next": "https://api.deezer.com/artist/1/top?limit=5&index=10"}

    assert slim(page) == {"data": [], "next_index": 10}
