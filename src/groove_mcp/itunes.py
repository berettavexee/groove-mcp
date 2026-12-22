"""iTunes Search API tools for MCP.

Apple's iTunes Search API — no authentication required.
API docs: https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/
"""

import httpx
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from .cache import cached_get
from .config import settings

ITUNES_SEARCH_BASE = "https://itunes.apple.com"


class ITunesBase(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ITunesTrack(ITunesBase):
    track_id: int
    track_name: str
    artist_name: str
    artist_id: int | None = None
    collection_name: str | None = None  # Album name
    collection_id: int | None = None
    track_number: int | None = None
    disc_number: int | None = None
    track_time_millis: int | None = None
    country: str | None = None
    currency: str | None = None
    primary_genre_name: str | None = None
    release_date: str | None = None
    preview_url: str | None = None
    artwork_url_100: str | None = None
    track_view_url: str | None = None
    is_streamable: bool | None = None


class ITunesAlbum(ITunesBase):
    collection_id: int
    collection_name: str
    artist_name: str
    artist_id: int | None = None
    track_count: int | None = None
    copyright: str | None = None
    country: str | None = None
    currency: str | None = None
    primary_genre_name: str | None = None
    release_date: str | None = None
    artwork_url_100: str | None = None
    collection_view_url: str | None = None


class ITunesArtist(ITunesBase):
    artist_id: int
    artist_name: str
    artist_link_url: str | None = None
    primary_genre_name: str | None = None
    primary_genre_id: int | None = None


class ITunesSearchResult(ITunesBase):
    result_count: int
    results: list[dict]


async def _search(
    term: str, entity: str, limit: int = 25, country: str = "US"
) -> ITunesSearchResult:
    """Make a search request to the iTunes API (with caching)."""
    params = {
        "term": term,
        "entity": entity,
        "limit": min(limit, 200),
        "country": country,
    }

    async def _fetch() -> dict:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{ITUNES_SEARCH_BASE}/search", params=params)
            resp.raise_for_status()
            return resp.json()

    if not settings.cache_enabled:
        return ITunesSearchResult(**await _fetch())

    data = await cached_get("itunes", "/search", params, _fetch)
    return ITunesSearchResult(**data)


async def _lookup(id_: int, entity: str, country: str = "US") -> ITunesSearchResult:
    """Make a lookup request to the iTunes API (with caching)."""
    params = {"id": id_, "entity": entity, "country": country}

    async def _fetch() -> dict:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{ITUNES_SEARCH_BASE}/lookup", params=params)
            resp.raise_for_status()
            return resp.json()

    if not settings.cache_enabled:
        return ITunesSearchResult(**await _fetch())

    data = await cached_get("itunes", "/lookup", params, _fetch)
    return ITunesSearchResult(**data)


async def search_tracks(
    query: str, limit: int = 25, country: str = "US"
) -> list[ITunesTrack]:
    """Search iTunes for tracks."""
    result = await _search(query, "song", limit, country)
    return [ITunesTrack(**r) for r in result.results]


async def search_albums(
    query: str, limit: int = 25, country: str = "US"
) -> list[ITunesAlbum]:
    """Search iTunes for albums."""
    result = await _search(query, "album", limit, country)
    return [ITunesAlbum(**r) for r in result.results]


async def search_artists(
    query: str, limit: int = 25, country: str = "US"
) -> list[ITunesArtist]:
    """Search iTunes for artists."""
    result = await _search(query, "musicArtist", limit, country)
    return [ITunesArtist(**r) for r in result.results]


async def lookup_track(track_id: int, country: str = "US") -> ITunesTrack | None:
    """Look up a track by its iTunes ID."""
    result = await _lookup(track_id, "song", country)
    if result.results:
        return ITunesTrack(**result.results[0])
    return None


async def lookup_album(album_id: int, country: str = "US") -> ITunesAlbum | None:
    """Look up an album by its iTunes ID."""
    result = await _lookup(album_id, "album", country)
    if result.results:
        return ITunesAlbum(**result.results[0])
    return None


async def get_album_tracks(album_id: int, country: str = "US") -> list[ITunesTrack]:
    """Get all tracks from an album."""
    result = await _lookup(album_id, "song", country)
    return [ITunesTrack(**r) for r in result.results if "trackName" in r]


async def get_artist_albums(
    artist_id: int, limit: int = 25, country: str = "US"
) -> list[ITunesAlbum]:
    """Get all albums from an artist."""
    result = await _lookup(artist_id, "album", country)
    albums = [ITunesAlbum(**r) for r in result.results if "collectionType" in r]
    return albums[:limit]
