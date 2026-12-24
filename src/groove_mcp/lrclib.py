"""LRCLIB lyrics tools for MCP.

LRCLIB provides free, synchronized (LRC) and plain-text lyrics.
No authentication required.

API docs: https://lrclib.net/docs
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .errors import NotFoundError
from .http import ApiClient

LRCLIB_API_BASE = "https://lrclib.net/api"

_api = ApiClient("lrclib", "LRCLIB", LRCLIB_API_BASE)

_FIELDS = (
    "id",
    "name",
    "artistName",
    "albumName",
    "duration",
    "instrumental",
    "plainLyrics",
    "syncedLyrics",
)


class LRCLIBTrack(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: int
    name: str  # Track name
    artist_name: str = Field(alias="artistName")
    album_name: str | None = Field(None, alias="albumName")
    duration: float | None = None  # seconds
    instrumental: bool = False
    plain_lyrics: str | None = Field(None, alias="plainLyrics")
    synced_lyrics: str | None = Field(None, alias="syncedLyrics")


def _keep_known_fields(data: Any) -> Any:
    """Drop the bulky word-level lyrics, unused here, before caching."""
    if isinstance(data, list):
        return [_keep_known_fields(item) for item in data]
    return {k: data[k] for k in _FIELDS if k in data}


async def search_lyrics(
    query: str,
    artist_name: str | None = None,
    album_name: str | None = None,
    limit: int = 10,
) -> list[LRCLIBTrack]:
    """Search LRCLIB for lyrics.

    Args:
        query: Track name, or free text when no filter is given.
        artist_name: Optional artist name filter.
        album_name: Optional album name filter.
        limit: Maximum number of results.
    """
    # The API ignores the filters as soon as the free-text "q" is present.
    if artist_name or album_name:
        params = {"track_name": query}
        if artist_name:
            params["artist_name"] = artist_name
        if album_name:
            params["album_name"] = album_name
    else:
        params = {"q": query}

    data = await _api.get("/search", params, transform=_keep_known_fields)
    return [LRCLIBTrack(**t) for t in (data or [])[: max(1, limit)]]


async def get_lyrics(
    track_name: str,
    artist_name: str,
    album_name: str | None = None,
    duration: float | None = None,
) -> LRCLIBTrack | None:
    """Get lyrics for a specific track, or None if there are none.

    Args:
        track_name: Name of the track.
        artist_name: Name of the artist.
        album_name: Optional album name for better matching.
        duration: Optional track duration in seconds (matched within 2 seconds).
    """
    params: dict = {"track_name": track_name, "artist_name": artist_name}
    if album_name:
        params["album_name"] = album_name
    if duration:
        params["duration"] = round(duration)
    return await _get_one("/get", params)


async def get_lyrics_by_id(lyrics_id: int) -> LRCLIBTrack | None:
    """Get lyrics by LRCLIB ID, or None if the ID is unknown."""
    return await _get_one(f"/get/{lyrics_id}")


async def _get_one(path: str, params: dict | None = None) -> LRCLIBTrack | None:
    try:
        data = await _api.get(path, params, transform=_keep_known_fields)
    except NotFoundError:
        return None
    return LRCLIBTrack(**data)
