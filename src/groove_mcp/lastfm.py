"""Last.fm metadata tools for MCP.

The Last.fm API now requires a paid subscription; these tools are only exposed
when a key is configured. ListenBrainz covers similar artists and charts for free.
API docs: https://www.last.fm/api
"""

from typing import Any

from pydantic import BaseModel, field_validator, model_validator

from .config import settings
from .errors import ConfigurationError, GrooveError
from .http import ApiClient

LASTFM_API_BASE = "https://ws.audioscrobbler.com/2.0"

_api = ApiClient("lastfm", "Last.fm", LASTFM_API_BASE)


class LastfmBase(BaseModel):
    name: str
    url: str | None = None
    mbid: str | None = None  # MusicBrainz ID
    listeners: int | None = None
    playcount: int | None = None

    @field_validator("*", mode="before")
    @classmethod
    def _empty_as_none(cls, value: Any) -> Any:
        # Last.fm sends "" in place of an empty object.
        return None if value == "" else value


class LastfmTrack(LastfmBase):
    duration: int | None = None  # milliseconds
    artist: dict | None = None
    album: dict | None = None
    toptags: dict | None = None
    wiki: dict | None = None


class LastfmArtist(LastfmBase):
    bio: dict | None = None
    tags: dict | None = None
    similar: dict | None = None

    @model_validator(mode="before")
    @classmethod
    def _flatten_stats(cls, data: Any) -> Any:
        return {**(data.get("stats") or {}), **data}


class LastfmAlbum(LastfmBase):
    artist: str | None = None
    tags: dict | None = None
    wiki: dict | None = None
    tracks: dict | None = None


def _check(data: Any) -> None:
    if "error" in data:
        raise GrooveError(f"Last.fm API error {data['error']}: {data.get('message')}")


async def _get(method: str, params: dict) -> dict:
    if not settings.lastfm_api_key:
        raise ConfigurationError(
            "LASTFM_API_KEY is not set. Get one at https://www.last.fm/api/account/create"
        )
    return await _api.get(
        "",
        {"method": method, "format": "json", **params},
        secret_params={"api_key": settings.lastfm_api_key},
        check=_check,
    )


async def search_tracks(query: str, limit: int = 25) -> dict:
    """Search Last.fm for tracks."""
    return await _get("track.search", {"track": query, "limit": limit})


async def search_artists(query: str, limit: int = 25) -> dict:
    """Search Last.fm for artists."""
    return await _get("artist.search", {"artist": query, "limit": limit})


async def get_track_info(artist: str, track: str) -> LastfmTrack:
    """Get detailed info for a track: tags, listeners, playcount, wiki."""
    data = await _get("track.getInfo", {"artist": artist, "track": track})
    return LastfmTrack(**data["track"])


async def get_artist_info(artist: str) -> LastfmArtist:
    """Get detailed info for an artist: bio, tags, similar artists, stats."""
    data = await _get("artist.getInfo", {"artist": artist})
    return LastfmArtist(**data["artist"])


async def get_album_info(artist: str, album: str) -> LastfmAlbum:
    """Get detailed info for an album: tags, wiki, tracklist, stats."""
    data = await _get("album.getInfo", {"artist": artist, "album": album})
    return LastfmAlbum(**data["album"])


async def get_similar_tracks(artist: str, track: str, limit: int = 10) -> dict:
    """Get tracks similar to the given track."""
    return await _get(
        "track.getSimilar", {"artist": artist, "track": track, "limit": limit}
    )


async def get_similar_artists(artist: str, limit: int = 10) -> dict:
    """Get artists similar to the given artist."""
    return await _get("artist.getSimilar", {"artist": artist, "limit": limit})
