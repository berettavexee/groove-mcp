"""LRCLIB lyrics tools for MCP.

LRCLIB provides free, synchronized (LRC) and plain-text lyrics.
No authentication required.

API docs: https://lrclib.net/docs
"""

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .cache import cached_get
from .config import settings

LRCLIB_API_BASE = "https://lrclib.net/api"


class LRCLIBBase(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class LRCLIBTrack(LRCLIBBase):
    id: int
    name: str  # Track name
    artist_name: str = Field(alias="artistName")
    album_name: str | None = Field(None, alias="albumName")
    duration: int | None = None  # seconds
    instrumental: bool = False
    plain_lyrics: str | None = Field(None, alias="plainLyrics")
    synced_lyrics: str | None = Field(None, alias="syncedLyrics")


class LRCLIBSearchResult(LRCLIBBase):
    results: list[LRCLIBTrack]


async def _get(endpoint: str, params: dict | None = None) -> dict | list:
    """Make a GET request to the LRCLIB API (with caching)."""

    async def _fetch() -> dict | list:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{LRCLIB_API_BASE}{endpoint}", params=params)
            resp.raise_for_status()
            return resp.json()

    if not settings.cache_enabled:
        return await _fetch()

    return await cached_get("lrclib", endpoint, params, _fetch)


async def search_lyrics(
    query: str,
    artist_name: str | None = None,
    album_name: str | None = None,
    limit: int = 10,
) -> list[LRCLIBTrack]:
    """Search LRCLIB for lyrics.

    Args:
        query: Track name or general search query.
        artist_name: Optional artist name filter.
        album_name: Optional album name filter.
        limit: Maximum number of results.
    """
    params: dict = {"q": query}
    if artist_name:
        params["artist_name"] = artist_name
    if album_name:
        params["album_name"] = album_name

    data = await _get("/search", params=params)
    if isinstance(data, list):
        return [LRCLIBTrack(**t) for t in data[:limit]]
    return []


async def get_lyrics(
    track_name: str,
    artist_name: str,
    album_name: str | None = None,
    duration: int | None = None,
) -> LRCLIBTrack | None:
    """Get lyrics for a specific track.

    Args:
        track_name: Name of the track.
        artist_name: Name of the artist.
        album_name: Optional album name for better matching.
        duration: Optional track duration in seconds for better matching.
    """
    params: dict = {
        "track_name": track_name,
        "artist_name": artist_name,
    }
    if album_name:
        params["album_name"] = album_name
    if duration:
        params["duration"] = duration

    data = await _get("/get", params=params)
    if isinstance(data, dict) and data.get("id"):
        return LRCLIBTrack(**data)
    return None


async def get_lyrics_by_id(lyrics_id: int) -> LRCLIBTrack | None:
    """Get lyrics by LRCLIB ID.

    Args:
        lyrics_id: LRCLIB track ID.
    """
    data = await _get(f"/get/{lyrics_id}")
    if isinstance(data, dict) and data.get("id"):
        return LRCLIBTrack(**data)
    return None
