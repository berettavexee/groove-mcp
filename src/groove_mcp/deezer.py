"""Deezer metadata tools for MCP.

Uses the Deezer public API (no authentication required for read-only metadata).
API docs: https://developers.deezer.com/api
"""

import asyncio
import re
from collections.abc import Iterable
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from .cache import FOREVER, cached_items, fetch_each
from .errors import GrooveError
from .http import ApiClient

DEEZER_API_BASE = "https://api.deezer.com"
DEEZER_CACHE_TTL = 86400  # Ranks, fans and availability change slowly.
EMPTY_CACHE_TTL = 3600  # What was not found may have just been released.
SEARCH_ENTITIES = frozenset(
    {"track", "album", "artist", "playlist", "podcast", "radio"}
)
PUBLIC_PARAMS = frozenset({"q", "limit", "index", "strict", "ordering"})

# Public, read-only catalog endpoints only. User libraries, profiles and all
# authenticated endpoints (/user/me, history, recommendations, etc.) are excluded.
_PUBLIC_PATH_RE = re.compile(
    r"^/(?:"
    r"search(?:/(?:track|album|artist|playlist|podcast|radio))?"
    r"|artist/[0-9]+(?:/(?:top|albums|related|playlists|radio|fans))?"
    r"|album/(?:[0-9]+(?:/(?:tracks|fans))?|upc:[0-9]{8,14})"
    r"|track/(?:[0-9]+|isrc:[A-Z]{2}[A-Z0-9]{3}[0-9]{7})"
    r"|playlist/[0-9]+(?:/(?:tracks|fans))?"
    r"|radio(?:/(?:lists|genres|[0-9]+(?:/tracks)?))?"
    r"|genre(?:/[0-9]+(?:/(?:artists|radios|podcasts))?)?"
    r"|chart(?:/[0-9]+(?:/(?:tracks|albums|artists|playlists|podcasts))?)?"
    r"|editorial(?:/[0-9]+(?:/(?:selection|charts|releases))?)?"
    r"|podcast/[0-9]+(?:/episodes)?"
    r"|episode/[0-9]+"
    r")$"
)


class DeezerAPIError(GrooveError):
    """Error returned in a Deezer JSON response (often with HTTP 200)."""

    QUOTA_EXCEEDED = 4
    SERVICE_BUSY = 700
    NOT_FOUND = 800

    def __init__(self, error: dict) -> None:
        self.error_type = error.get("type", "UnknownError")
        self.code = error.get("code")
        self.retryable = self.code in (self.QUOTA_EXCEEDED, self.SERVICE_BUSY)
        self.message = error.get("message", "Unknown Deezer API error")
        super().__init__(
            f"Deezer API error {self.code} ({self.error_type}): {self.message}"
        )


class DeezerModel(BaseModel):
    """Base model that preserves fields unknown to this version of the client."""

    model_config = ConfigDict(extra="allow")


class DeezerTrack(DeezerModel):
    id: int
    title: str
    title_short: str | None = None
    duration: int | None = None  # seconds
    track_position: int | None = None
    disk_number: int | None = None
    rank: int | None = None
    explicit_lyrics: bool = False
    preview: str | None = None
    bpm: float | None = None
    isrc: str | None = None

    artist: dict | None = None
    album: dict | None = None


class DeezerAlbum(DeezerModel):
    id: int
    title: str
    upc: str | None = None
    release_date: str | None = None
    record_type: str | None = None
    track_count: int | None = Field(
        default=None, validation_alias=AliasChoices("nb_tracks", "track_count")
    )
    duration: int | None = None
    explicit_lyrics: bool = False
    label: str | None = None
    cover: str | None = None
    cover_big: str | None = None
    cover_xl: str | None = None
    genres: dict | None = None

    artist: dict | None = None
    tracks: dict | None = None


class DeezerArtist(DeezerModel):
    id: int
    name: str
    picture: str | None = None
    picture_big: str | None = None
    nb_album: int | None = None
    nb_fan: int | None = None
    radio: bool = False


class DeezerSearchResult(DeezerModel):
    data: list[dict]
    total: int | None = None
    next: str | None = None


def _check(data: Any) -> None:
    """Raise on errors, which Deezer frequently returns with HTTP 200."""
    if isinstance(data, dict) and "error" in data:
        error = data["error"]
        if not isinstance(error, dict):
            error = {"message": str(error)}
        raise DeezerAPIError(error)


# The quota is 50 requests per 5 seconds.
_api = ApiClient(
    "deezer", "Deezer", DEEZER_API_BASE, min_interval=0.1, follow_redirects=False
)


def _ttl(data: Any) -> int:
    is_empty = isinstance(data, dict) and data.get("data") == []
    return EMPTY_CACHE_TTL if is_empty else DEEZER_CACHE_TTL


async def _get(path: str, params: dict | None = None) -> dict:
    """Make a GET request to the Deezer API (with caching)."""
    return await _api.get(path, params, check=_check, ttl=_ttl)


# Image variants, hashes, API links and signed URLs: bulky, useless to a model.
_BULKY_FIELDS = frozenset(
    {
        "available_countries",
        "checksum",
        "cover",
        "cover_medium",
        "cover_small",
        "cover_xl",
        "explicit_content_cover",
        "explicit_content_lyrics",
        "md5_image",
        "picture",
        "picture_medium",
        "picture_small",
        "picture_type",
        "picture_xl",
        "preview",
        "share",
        "track_token",
        "tracklist",
        "type",
    }
)


# Also dropped in lists: links derive from the ID, images are in the `*_info` tools.
_DETAIL_FIELDS = frozenset(
    {
        "cover_big",
        "link",
        "picture_big",
        "radio",
        "time_add",
        "title_short",
        "title_version",
    }
)
_NEXT_INDEX = re.compile(r"[?&]index=(\d+)")


def _shorten(item: Any) -> Any:
    """Keep what is needed to choose an item in a list."""
    if not isinstance(item, dict):
        return item
    item = {k: v for k, v in item.items() if k not in _DETAIL_FIELDS}
    for key in ("artist", "album", "user", "creator"):
        if isinstance(item.get(key), dict):
            item[key] = {
                k: v for k, v in item[key].items() if k in ("id", "name", "title")
            }
    # Only the unusual values are worth mentioning.
    for key, usual in (("readable", True), ("explicit_lyrics", False)):
        if item.get(key) is usual:
            del item[key]
    if contributors := item.pop("contributors", None):
        main = (item.get("artist") or {}).get("id")
        if guests := [c["name"] for c in contributors if c.get("id") != main]:
            item["contributors"] = guests
    return item


def slim(data: Any, keep: frozenset[str] = frozenset()) -> Any:
    """Drop redundant or empty fields, and shorten the items of lists.

    One image size (`*_big`) is kept, except in lists.
    """
    if isinstance(data, list):
        return [_shorten(slim(item, keep)) for item in data]
    if not isinstance(data, dict):
        return data
    result = {
        key: slim(value, keep)
        for key, value in data.items()
        if (key in keep or key not in _BULKY_FIELDS) and value not in (None, "")
    }
    if match := _NEXT_INDEX.search(str(data.get("next") or "")):
        del result["next"]  # no tool accepts this URL
        result["next_index"] = int(match[1])
    return result


def _normalize_params(params: dict | None) -> dict | None:
    """Allow only documented public parameters and normalize pagination."""
    if not params:
        return None

    unsupported = set(params).difference(PUBLIC_PARAMS)
    if unsupported:
        names = ", ".join(sorted(unsupported))
        raise ValueError(f"Unsupported Deezer query parameters: {names}")

    normalized = dict(params)
    for key in ("limit", "index"):
        if key not in normalized:
            continue
        value = normalized[key]
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"Deezer parameter {key!r} must be an integer")
        if key == "limit":
            normalized[key] = max(1, min(value, 100))
        else:
            normalized[key] = max(0, value)
    return normalized


async def get_public(path: str, params: dict | None = None) -> dict:
    """Return raw JSON from an allowed public Deezer GET endpoint.

    The path and parameter allowlists keep this tool read-only and prevent
    access to user libraries, authenticated endpoints and credentials.
    """
    if not _PUBLIC_PATH_RE.fullmatch(path):
        raise ValueError(f"Unsupported or non-public Deezer path: {path!r}")

    return await _get(path, _normalize_params(params))


def _pagination(limit: int, index: int) -> dict[str, int]:
    return {"limit": max(1, min(limit, 100)), "index": max(0, index)}


async def search_data(
    query: str, entity: str = "track", limit: int = 25, index: int = 0
) -> dict:
    """Return the raw Deezer search response, including pagination fields."""
    if entity not in SEARCH_ENTITIES:
        entities = ", ".join(sorted(SEARCH_ENTITIES))
        raise ValueError(f"entity must be one of: {entities}")
    params = {"q": query, **_pagination(limit, index)}
    return await get_public(f"/search/{entity}", params)


async def search(
    query: str, entity: str = "track", limit: int = 25, index: int = 0
) -> DeezerSearchResult:
    """Search Deezer for tracks, albums, artists, playlists, podcasts or radios.

    Args:
        query: Search query string.
        entity: One of "track", "album", "artist", "playlist", "podcast" or
            "radio".
        limit: Maximum number of results (default 25, max 100).
        index: Pagination offset.
    """
    data = await search_data(query, entity, limit, index)
    return DeezerSearchResult(**data)


async def get_track_data(track_id: int) -> dict:
    """Return all raw metadata for a Deezer track."""
    return await get_public(f"/track/{track_id}")


async def get_track(track_id: int) -> DeezerTrack:
    """Get detailed metadata for a Deezer track.

    Returns BPM, ISRC, duration, artist, album, and more.
    """
    data = await get_track_data(track_id)
    return DeezerTrack(**data)


async def _fetch_identities(track_ids: list[int]) -> dict[int, dict]:
    return {
        track_id: {
            "isrc": data.get("isrc") or "",
            "year": int((data.get("release_date") or "0")[:4]) or None,
        }
        for track_id, data in (await fetch_each(track_ids, get_track_data)).items()
    }


async def get_identities(track_ids: Iterable[int]) -> dict[int, dict]:
    """ISRC and release year of many tracks, without those that Deezer refuses.

    Unlike ranks and availability, they do not change: they never expire.
    """

    def ttl(identity: dict) -> float:
        return FOREVER if identity["isrc"] and identity["year"] else 7 * 86400

    found, _ = await cached_items(
        "deezer", "/identity", track_ids, _fetch_identities, ttl
    )
    return found


async def _fetch_sample(playlist_id: int) -> list[dict]:
    data = await _api.get(
        f"/playlist/{playlist_id}/tracks", {"limit": 100}, check=_check, cache=False
    )
    return [
        {
            "id": track["id"],
            "title": track["title"],
            "duration": track["duration"],
            "rank": track.get("rank"),
            "readable": track.get("readable", True),
            "artist": {k: track["artist"][k] for k in ("id", "name")},
            "album": {k: track["album"][k] for k in ("id", "title")},
        }
        for track in data["data"]
        # Withdrawn tracks and personal files have no ID, album or artist.
        if track.get("id")
        and (track.get("artist") or {}).get("id")
        and (track.get("album") or {}).get("id")
    ]


async def get_playlist_samples(playlist_ids: Iterable[int]) -> list[list[dict]]:
    """First 100 tracks of many playlists, without those that Deezer refuses."""
    samples, _ = await cached_items(
        "deezer",
        "/playlist-sample",
        playlist_ids,
        lambda ids: fetch_each(ids, _fetch_sample),
        ttl=lambda _: 7 * 86400,
    )
    return list(samples.values())


async def get_track_by_isrc(isrc: str) -> dict:
    """Return all raw metadata for the track matching an ISRC."""
    return await get_public(f"/track/isrc:{isrc.replace('-', '').strip().upper()}")


async def get_album_by_upc(upc: str) -> dict:
    """Return all raw metadata for the album matching a UPC/EAN barcode."""
    return await get_public(f"/album/upc:{upc.strip()}")


async def get_album_data(album_id: int) -> dict:
    """Return all raw metadata for a Deezer album."""
    return await get_public(f"/album/{album_id}")


async def get_album(album_id: int) -> DeezerAlbum:
    """Get detailed metadata for a Deezer album.

    Returns tracklist, label, release date, cover URLs, genres, and more.
    """
    data = await get_album_data(album_id)
    return DeezerAlbum(**data)


async def get_artist_data(artist_id: int) -> dict:
    """Return all raw metadata for a Deezer artist."""
    return await get_public(f"/artist/{artist_id}")


async def get_artist(artist_id: int) -> DeezerArtist:
    """Get metadata for a Deezer artist."""
    data = await get_artist_data(artist_id)
    return DeezerArtist(**data)


async def get_artist_top_data(artist_id: int, limit: int = 10, index: int = 0) -> dict:
    """Return an artist's top tracks with raw pagination metadata."""
    return await get_public(f"/artist/{artist_id}/top", _pagination(limit, index))


async def get_artist_top(
    artist_id: int, limit: int = 10, index: int = 0
) -> list[DeezerTrack]:
    """Get an artist's top tracks on Deezer."""
    data = await get_artist_top_data(artist_id, limit, index)
    return [DeezerTrack(**t) for t in data.get("data", [])]


async def get_artist_albums_data(
    artist_id: int, limit: int = 25, index: int = 0
) -> dict:
    """Return an artist's albums with raw pagination metadata."""
    return await get_public(f"/artist/{artist_id}/albums", _pagination(limit, index))


async def get_artist_albums(
    artist_id: int, limit: int = 25, index: int = 0
) -> list[DeezerAlbum]:
    """Get an artist's albums on Deezer."""
    data = await get_artist_albums_data(artist_id, limit, index)
    return [DeezerAlbum(**a) for a in data.get("data", [])]


async def get_artist_related(artist_id: int, limit: int = 25, index: int = 0) -> dict:
    """Return artists related to a Deezer artist."""
    return await get_public(f"/artist/{artist_id}/related", _pagination(limit, index))


async def get_artist_playlists(artist_id: int, limit: int = 25, index: int = 0) -> dict:
    """Return playlists associated with a Deezer artist."""
    return await get_public(f"/artist/{artist_id}/playlists", _pagination(limit, index))


async def get_artist_radio(artist_id: int, limit: int = 50, index: int = 0) -> dict:
    """Return tracks from an artist's Deezer radio."""
    return await get_public(f"/artist/{artist_id}/radio", _pagination(limit, index))


async def get_album_tracks(album_id: int, limit: int = 50, index: int = 0) -> dict:
    """Return an album's tracks with raw pagination metadata."""
    return await get_public(f"/album/{album_id}/tracks", _pagination(limit, index))


async def get_playlist(playlist_id: int) -> dict:
    """Return all raw metadata for a Deezer playlist."""
    return await get_public(f"/playlist/{playlist_id}")


async def get_playlist_tracks(
    playlist_id: int, limit: int = 50, index: int = 0
) -> dict:
    """Return a playlist's tracks with raw pagination metadata."""
    return await get_public(
        f"/playlist/{playlist_id}/tracks", _pagination(limit, index)
    )


async def get_radio(radio_id: int) -> dict:
    """Return all raw metadata for a Deezer radio."""
    return await get_public(f"/radio/{radio_id}")


async def get_radio_tracks(radio_id: int, limit: int = 50, index: int = 0) -> dict:
    """Return tracks from a Deezer radio."""
    return await get_public(f"/radio/{radio_id}/tracks", _pagination(limit, index))


async def get_chart(genre_id: int = 0) -> dict:
    """Return all Deezer chart categories for a genre (0 means all genres)."""
    path = "/chart" if genre_id == 0 else f"/chart/{genre_id}"
    return await get_public(path)


ARTIST_OVERVIEW_INCLUDES = frozenset({"top", "albums", "related", "playlists", "radio"})
ALBUM_OVERVIEW_INCLUDES = frozenset({"tracks", "artist"})
TRACK_OVERVIEW_INCLUDES = frozenset({"album", "artist"})


def _normalize_include(
    include: list[str] | None,
    allowed: frozenset[str],
    default: tuple[str, ...],
) -> tuple[str, ...]:
    selected = default if include is None else tuple(include)
    unknown = set(selected).difference(allowed)
    if unknown:
        names = ", ".join(sorted(unknown))
        raise ValueError(f"Unsupported overview includes: {names}")
    return tuple(dict.fromkeys(selected))


async def get_artist_overview(
    artist_id: int,
    include: list[str] | None = None,
    limit: int = 10,
    index: int = 0,
) -> dict:
    """Aggregate artist metadata and selected related resources concurrently.

    Default includes are "top", "albums" and "related". Other allowed values
    are "playlists" and "radio".
    """
    selected = _normalize_include(
        include,
        ARTIST_OVERVIEW_INCLUDES,
        ("top", "albums", "related"),
    )
    calls = {"artist": get_artist_data(artist_id)}
    if "top" in selected:
        calls["top"] = get_artist_top_data(artist_id, limit, index)
    if "albums" in selected:
        calls["albums"] = get_artist_albums_data(artist_id, limit, index)
    if "related" in selected:
        calls["related"] = get_artist_related(artist_id, limit, index)
    if "playlists" in selected:
        calls["playlists"] = get_artist_playlists(artist_id, limit, index)
    if "radio" in selected:
        calls["radio"] = get_artist_radio(artist_id, limit, index)

    keys = tuple(calls)
    results = await asyncio.gather(*calls.values())
    return dict(zip(keys, results, strict=True))


async def get_album_overview(
    album_id: int,
    include: list[str] | None = None,
    limit: int = 50,
    index: int = 0,
) -> dict:
    """Aggregate album metadata, its tracks and optionally its full artist."""
    selected = _normalize_include(
        include, ALBUM_OVERVIEW_INCLUDES, ("tracks", "artist")
    )
    album = await get_album_data(album_id)
    result = {"album": album}
    calls = {}

    if "tracks" in selected:
        calls["tracks"] = get_album_tracks(album_id, limit, index)
    if "artist" in selected:
        artist_id = (album.get("artist") or {}).get("id")
        if artist_id is None:
            result["artist"] = None
        else:
            calls["artist"] = get_artist_data(int(artist_id))

    if calls:
        keys = tuple(calls)
        results = await asyncio.gather(*calls.values())
        result.update(zip(keys, results, strict=True))
    return result


async def get_track_overview(track_id: int, include: list[str] | None = None) -> dict:
    """Aggregate track metadata and optionally its full album and artist."""
    selected = _normalize_include(include, TRACK_OVERVIEW_INCLUDES, ("album", "artist"))
    track = await get_track_data(track_id)
    result = {"track": track}
    calls = {}

    if "album" in selected:
        album_id = (track.get("album") or {}).get("id")
        if album_id is None:
            result["album"] = None
        else:
            calls["album"] = get_album_data(int(album_id))
    if "artist" in selected:
        artist_id = (track.get("artist") or {}).get("id")
        if artist_id is None:
            result["artist"] = None
        else:
            calls["artist"] = get_artist_data(int(artist_id))

    if calls:
        keys = tuple(calls)
        results = await asyncio.gather(*calls.values())
        result.update(zip(keys, results, strict=True))
    return result
