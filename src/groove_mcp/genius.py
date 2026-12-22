"""Genius metadata tools for MCP.

Genius is the world's largest crow-sourced database of song lyrics
and musical knowledge. Free API with optional authentication.

API docs: https://docs.genius.com/
"""

import httpx
from pydantic import BaseModel, ConfigDict

from .cache import cached_get
from .config import settings

GENIUS_API_BASE = "https://api.genius.com"


class GeniusBase(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class GeniusSong(GeniusBase):
    id: int
    title: str
    full_title: str | None = None
    url: str | None = None
    header_image_url: str | None = None
    song_art_image_url: str | None = None

    artist_names: str | None = None
    primary_artist: dict | None = None
    primary_artist_names: str | None = None

    album: dict | None = None
    release_date: str | None = None
    release_date_for_display: str | None = None

    lyrics_state: str | None = None  # complete, incomplete
    annotation_count: int | None = None
    pyongs_count: int | None = None  # Genius upvotes


class GeniusArtist(GeniusBase):
    id: int
    name: str
    url: str | None = None
    image_url: str | None = None
    header_image_url: str | None = None
    followers_count: int | None = None
    is_verified: bool = False

    # From artist endpoint
    description: str | None = None
    instagram: str | None = None
    twitter: str | None = None


class GeniusAlbum(GeniusBase):
    id: int
    name: str
    full_title: str | None = None
    url: str | None = None
    cover_art_url: str | None = None
    release_date: str | None = None

    artist: dict | None = None


class GeniusAnnotation(GeniusBase):
    id: int
    body: dict | None = None  # Contains "plain" text
    votes_total: int | None = None
    verified: bool = False


class GeniusSearchResult(GeniusBase):
    hits: list[dict]


def _headers() -> dict:
    """Build request headers with optional auth token."""
    headers = {}
    if settings.genius_access_token:
        headers["Authorization"] = f"Bearer {settings.genius_access_token}"
    return headers


async def _get(endpoint: str, params: dict | None = None) -> dict:
    """Make a GET request to the Genius API (with caching)."""

    async def _fetch() -> dict:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{GENIUS_API_BASE}{endpoint}",
                params=params,
                headers=_headers(),
            )
            resp.raise_for_status()
            data = resp.json()
            meta = data.get("meta", {})
            if meta.get("status") not in (200, None):
                raise ValueError(f"Genius API error: {meta.get('message', 'Unknown')}")
            return data.get("response", data)

    if not settings.cache_enabled:
        return await _fetch()

    return await cached_get("genius", endpoint, params, _fetch)


async def search_songs(query: str, limit: int = 10) -> list[GeniusSong]:
    """Search Genius for songs.

    Args:
        query: Search query (e.g. "Daft Punk One More Time").
        limit: Maximum number of results (max 20 per page).
    """
    data = await _get("/search", params={"q": query, "per_page": min(limit, 20)})
    hits = data.get("hits", [])
    return [GeniusSong(**h["result"]) for h in hits[:limit]]


async def get_song(song_id: int) -> GeniusSong:
    """Get a song by Genius ID.

    Args:
        song_id: Genius song ID.
    """
    data = await _get(f"/songs/{song_id}")
    return GeniusSong(**data.get("song", {}))


async def get_song_lyrics(song_id: int) -> str | None:
    """Get the plain-text lyrics for a song.

    Note: Genius does not provide lyrics directly via the API.
    This returns the song's Genius URL where lyrics can be found,
    or None if lyrics are not available.

    For actual lyrics text, use the LRCLIB or Lyrics.ovh tools.

    Args:
        song_id: Genius song ID.
    """
    song = await get_song(song_id)
    if song.lyrics_state == "complete":
        return song.url
    return None


async def get_song_annotations(song_id: int) -> list[GeniusAnnotation]:
    """Get annotations (explanations) for a song.

    Args:
        song_id: Genius song ID.
    """
    data = await _get(f"/songs/{song_id}/annotations")
    annotations = data.get("annotations", [])
    return [GeniusAnnotation(**a) for a in annotations]


async def get_artist(artist_id: int) -> GeniusArtist:
    """Get an artist by Genius ID.

    Args:
        artist_id: Genius artist ID.
    """
    data = await _get(f"/artists/{artist_id}")
    return GeniusArtist(**data.get("artist", {}))


async def get_artist_songs(
    artist_id: int, limit: int = 20, sort: str = "popularity"
) -> list[GeniusSong]:
    """Get songs by an artist.

    Args:
        artist_id: Genius artist ID.
        limit: Maximum number of songs (max 50 per page).
        sort: "popularity", "title", or "release_date".
    """
    data = await _get(
        f"/artists/{artist_id}/songs",
        params={"per_page": min(limit, 50), "sort": sort},
    )
    songs = data.get("songs", [])
    return [GeniusSong(**s) for s in songs[:limit]]


async def search_artists(query: str, limit: int = 10) -> list[GeniusArtist]:
    """Search Genius for artists.

    Args:
        query: Search query.
        limit: Maximum number of results.
    """
    # Genius doesn't have a dedicated artist search endpoint.
    # We search songs and extract unique artists.
    data = await _get("/search", params={"q": query, "per_page": 20})
    hits = data.get("hits", [])
    seen_ids: set[int] = set()
    artists: list[GeniusArtist] = []
    for hit in hits:
        result = hit.get("result", {})
        primary = result.get("primary_artist", {})
        artist_id = primary.get("id")
        if artist_id and artist_id not in seen_ids:
            seen_ids.add(artist_id)
            artists.append(GeniusArtist(**primary))
            if len(artists) >= limit:
                break
    return artists


async def get_album(album_id: int) -> GeniusAlbum:
    """Get an album by Genius ID.

    Args:
        album_id: Genius album ID.
    """
    data = await _get(f"/albums/{album_id}")
    return GeniusAlbum(**data.get("album", {}))
