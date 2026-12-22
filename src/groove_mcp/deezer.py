"""Deezer metadata tools for MCP.

Uses the Deezer public API (no authentication required for read-only metadata).
API docs: https://developers.deezer.com/api
"""

import httpx
from pydantic import BaseModel

from .cache import cached_get
from .config import settings

DEEZER_API_BASE = "https://api.deezer.com"


class DeezerTrack(BaseModel):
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


class DeezerAlbum(BaseModel):
    id: int
    title: str
    upc: str | None = None
    release_date: str | None = None
    record_type: str | None = None
    track_count: int | None = None  # nb_tracks
    duration: int | None = None
    explicit_lyrics: bool = False
    label: str | None = None
    cover: str | None = None
    cover_big: str | None = None
    cover_xl: str | None = None
    genres: dict | None = None

    artist: dict | None = None
    tracks: dict | None = None


class DeezerArtist(BaseModel):
    id: int
    name: str
    picture: str | None = None
    picture_big: str | None = None
    nb_album: int | None = None
    nb_fan: int | None = None
    radio: bool = False


class DeezerSearchResult(BaseModel):
    data: list[dict]
    total: int
    next: str | None = None


async def _get(path: str, params: dict | None = None) -> dict:
    """Make a GET request to the Deezer API (with caching)."""
    url = f"{DEEZER_API_BASE}{path}"

    async def _fetch() -> dict:
        async with httpx.AsyncClient() as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            return resp.json()

    if not settings.cache_enabled:
        return await _fetch()

    return await cached_get("deezer", path, params, _fetch)


async def search(
    query: str, entity: str = "track", limit: int = 25
) -> DeezerSearchResult:
    """Search Deezer for tracks, albums, artists, or playlists.

    Args:
        query: Search query string.
        entity: One of "track", "album", "artist", "playlist".
        limit: Maximum number of results (default 25, max 100).
    """
    limit = min(limit, 100)
    data = await _get(f"/search/{entity}", params={"q": query, "limit": limit})
    return DeezerSearchResult(**data)


async def get_track(track_id: int) -> DeezerTrack:
    """Get detailed metadata for a Deezer track.

    Returns BPM, ISRC, duration, artist, album, and more.
    """
    data = await _get(f"/track/{track_id}")
    return DeezerTrack(**data)


async def get_album(album_id: int) -> DeezerAlbum:
    """Get detailed metadata for a Deezer album.

    Returns tracklist, label, release date, cover URLs, genres, and more.
    """
    data = await _get(f"/album/{album_id}")
    return DeezerAlbum(**data)


async def get_artist(artist_id: int) -> DeezerArtist:
    """Get metadata for a Deezer artist."""
    data = await _get(f"/artist/{artist_id}")
    return DeezerArtist(**data)


async def get_artist_top(artist_id: int, limit: int = 10) -> list[DeezerTrack]:
    """Get an artist's top tracks on Deezer."""
    data = await _get(f"/artist/{artist_id}/top", params={"limit": limit})
    return [DeezerTrack(**t) for t in data.get("data", [])]


async def get_artist_albums(artist_id: int, limit: int = 25) -> list[DeezerAlbum]:
    """Get an artist's albums on Deezer."""
    data = await _get(f"/artist/{artist_id}/albums", params={"limit": limit})
    return [DeezerAlbum(**a) for a in data.get("data", [])]
