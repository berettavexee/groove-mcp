"""Last.fm metadata tools for MCP.

Uses the Last.fm API. Requires an API key from https://www.last.fm/api/account/create
API docs: https://www.last.fm/api
"""

import httpx
from pydantic import BaseModel

from .cache import cached_get
from .config import settings

LASTFM_API_BASE = "https://ws.audioscrobbler.com/2.0"


class LastfmTrack(BaseModel):
    name: str
    url: str | None = None
    duration: int | None = None  # milliseconds
    listeners: int | None = None
    playcount: int | None = None
    mbid: str | None = None  # MusicBrainz ID

    artist: dict | None = None
    album: dict | None = None
    toptags: dict | None = None
    wiki: dict | None = None


class LastfmArtist(BaseModel):
    name: str
    url: str | None = None
    mbid: str | None = None
    listeners: int | None = None
    playcount: int | None = None

    bio: dict | None = None
    tags: dict | None = None
    similar: dict | None = None


class LastfmAlbum(BaseModel):
    name: str
    url: str | None = None
    mbid: str | None = None
    listeners: int | None = None
    playcount: int | None = None

    artist: str | None = None
    tags: dict | None = None
    wiki: dict | None = None
    tracks: dict | None = None


async def _get(method: str, params: dict) -> dict:
    """Make a GET request to the Last.fm API (with caching)."""
    if not settings.lastfm_api_key:
        raise ValueError(
            "LASTFM_API_KEY is not set. Get one at https://www.last.fm/api/account/create"
        )

    params = {
        "method": method,
        "api_key": settings.lastfm_api_key,
        "format": "json",
        **params,
    }

    async def _fetch() -> dict:
        async with httpx.AsyncClient() as client:
            resp = await client.get(LASTFM_API_BASE, params=params)
            resp.raise_for_status()
            data = resp.json()
            if "error" in data:
                raise ValueError(
                    f"Last.fm API error {data['error']}: {data.get('message')}"
                )
            return data

    if not settings.cache_enabled:
        return await _fetch()

    # Don't cache the API key in the cache key
    cache_params = {k: v for k, v in params.items() if k != "api_key"}
    return await cached_get("lastfm", method, cache_params, _fetch)


async def search_tracks(query: str, limit: int = 25) -> dict:
    """Search Last.fm for tracks."""
    return await _get("track.search", {"track": query, "limit": limit})


async def search_artists(query: str, limit: int = 25) -> dict:
    """Search Last.fm for artists."""
    return await _get("artist.search", {"artist": query, "limit": limit})


async def search_albums(query: str, limit: int = 25) -> dict:
    """Search Last.fm for albums."""
    return await _get("album.search", {"album": query, "limit": limit})


async def get_track_info(
    artist: str, track: str, username: str | None = None
) -> LastfmTrack:
    """Get detailed info for a track: tags, listeners, playcount, wiki, similar."""
    params: dict = {"artist": artist, "track": track}
    if username:
        params["username"] = username
    data = await _get("track.getInfo", params)
    return LastfmTrack(**data.get("track", {}))


async def get_artist_info(artist: str, username: str | None = None) -> LastfmArtist:
    """Get detailed info for an artist: bio, tags, similar artists, stats."""
    params: dict = {"artist": artist}
    if username:
        params["username"] = username
    data = await _get("artist.getInfo", params)
    return LastfmArtist(**data.get("artist", {}))


async def get_album_info(
    artist: str, album: str, username: str | None = None
) -> LastfmAlbum:
    """Get detailed info for an album: tags, wiki, tracklist, stats."""
    params: dict = {"artist": artist, "album": album}
    if username:
        params["username"] = username
    data = await _get("album.getInfo", params)
    return LastfmAlbum(**data.get("album", {}))


async def get_similar_tracks(artist: str, track: str, limit: int = 10) -> dict:
    """Get tracks similar to the given track."""
    return await _get(
        "track.getSimilar", {"artist": artist, "track": track, "limit": limit}
    )


async def get_similar_artists(artist: str, limit: int = 10) -> dict:
    """Get artists similar to the given artist."""
    return await _get("artist.getSimilar", {"artist": artist, "limit": limit})


async def get_top_tags() -> dict:
    """Get the overall top tags on Last.fm."""
    return await _get("tag.getTopTags", {})
