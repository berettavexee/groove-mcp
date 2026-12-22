"""ListenBrainz metadata tools for MCP.

ListenBrainz is a free and open source music stats platform by MetaBrainz
Foundation (same organization as MusicBrainz).

The Last.fm-compatible API (/2.0/) was discontinued. This module uses:
- Native API at /1/ — user stats, sitewide stats, metadata lookup
- Labs API — recording search with fuzzy matching against MusicBrainz

No authentication required for read-only access.
API docs: https://listenbrainz.readthedocs.io/
"""

import httpx
from pydantic import BaseModel, ConfigDict

from .cache import cached_get
from .config import settings

LISTENBRAINZ_API_BASE = "https://api.listenbrainz.org/1"
LISTENBRAINZ_LABS_BASE = "https://labs.api.listenbrainz.org"


class ListenBrainzBase(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class ListenBrainzUserStats(ListenBrainzBase):
    user_id: str
    total_listen_count: int | None = None
    total_artists: int | None = None
    total_releases: int | None = None
    total_recordings: int | None = None

    top_artists: list[dict] | None = None
    top_releases: list[dict] | None = None
    top_recordings: list[dict] | None = None


class ListenBrainzArtistStat(ListenBrainzBase):
    artist_mbids: list[str] | None = None
    artist_name: str
    listen_count: int | None = None


class ListenBrainzRecordingStat(ListenBrainzBase):
    recording_mbid: str | None = None
    recording_name: str | None = None
    artist_mbids: list[str] | None = None
    artist_name: str | None = None
    release_name: str | None = None
    listen_count: int | None = None


class ListenBrainzMetadata(ListenBrainzBase):
    recording_mbid: str | None = None
    recording_name: str | None = None
    artist_mbids: list[str] | None = None
    artist_names: list[str] | None = None
    release_mbid: str | None = None
    release_name: str | None = None
    tags: list[dict] | None = None


async def _get(
    endpoint: str, params: dict | None = None, base: str = LISTENBRAINZ_API_BASE
) -> dict:
    """Make a GET request to the ListenBrainz API (with caching)."""

    async def _fetch() -> dict:
        headers = {}
        if settings.listenbrainz_token:
            headers["Authorization"] = f"Token {settings.listenbrainz_token}"

        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{base}{endpoint}", params=params, headers=headers)
            resp.raise_for_status()
            return resp.json()

    if not settings.cache_enabled:
        return await _fetch()

    service = "listenbrainz_labs" if "labs" in base else "listenbrainz"
    return await cached_get(service, endpoint, params, _fetch)


# --- User stats ---


async def get_user_stats(username: str) -> ListenBrainzUserStats:
    """Get listening stats for a ListenBrainz user.

    Args:
        username: ListenBrainz username.
    """
    data = await _get(f"/stats/user/{username}")
    return ListenBrainzUserStats(**data.get("payload", {}))


async def get_user_top_artists(
    username: str, limit: int = 10, time_range: str = "all_time"
) -> list[ListenBrainzArtistStat]:
    """Get a user's top artists.

    Args:
        username: ListenBrainz username.
        limit: Maximum number of artists (max 100).
        time_range: "this_week", "this_month", "this_year", "all_time".
    """
    data = await _get(
        f"/stats/user/{username}/artists",
        params={"limit": min(limit, 100), "range": time_range},
    )
    artists = data.get("payload", {}).get("artists", [])
    return [ListenBrainzArtistStat(**a) for a in artists]


async def get_user_top_tracks(
    username: str, limit: int = 10, time_range: str = "all_time"
) -> list[ListenBrainzRecordingStat]:
    """Get a user's top tracks.

    Args:
        username: ListenBrainz username.
        limit: Maximum number of tracks (max 100).
        time_range: "this_week", "this_month", "this_year", "all_time".
    """
    data = await _get(
        f"/stats/user/{username}/recordings",
        params={"limit": min(limit, 100), "range": time_range},
    )
    recordings = data.get("payload", {}).get("recordings", [])
    return [ListenBrainzRecordingStat(**r) for r in recordings]


async def get_user_listening_now(username: str) -> dict | None:
    """Get what a user is currently listening to.

    Args:
        username: ListenBrainz username.
    """
    data = await _get(f"/user/{username}/playing-now")
    payload = data.get("payload", {})
    if payload.get("listens"):
        return payload["listens"][0]
    return None


async def get_user_recent_listens(username: str, limit: int = 10) -> list[dict]:
    """Get a user's recent listening history.

    Args:
        username: ListenBrainz username.
        limit: Maximum number of listens (max 100).
    """
    data = await _get(f"/user/{username}/listens", params={"limit": min(limit, 100)})
    return data.get("payload", {}).get("listens", [])


# --- Sitewide stats ---


async def get_sitewide_top_artists(
    limit: int = 10, time_range: str = "this_week"
) -> list[ListenBrainzArtistStat]:
    """Get the most listened artists across all of ListenBrainz.

    Args:
        limit: Maximum number of artists (max 100).
        time_range: "this_week", "this_month", "this_year", "all_time".
    """
    data = await _get(
        "/stats/sitewide/artists",
        params={"limit": min(limit, 100), "range": time_range},
    )
    artists = data.get("payload", {}).get("artists", [])
    return [ListenBrainzArtistStat(**a) for a in artists]


async def get_sitewide_top_tracks(
    limit: int = 10, time_range: str = "this_week"
) -> list[ListenBrainzRecordingStat]:
    """Get the most listened tracks across all of ListenBrainz.

    Args:
        limit: Maximum number of tracks (max 100).
        time_range: "this_week", "this_month", "this_year", "all_time".
    """
    data = await _get(
        "/stats/sitewide/recordings",
        params={"limit": min(limit, 100), "range": time_range},
    )
    recordings = data.get("payload", {}).get("recordings", [])
    return [ListenBrainzRecordingStat(**r) for r in recordings]


# --- Metadata lookup ---


async def get_metadata_for_recording(
    recording_name: str, artist_name: str
) -> list[ListenBrainzMetadata]:
    """Look up MusicBrainz metadata for a recording by name.

    Args:
        recording_name: Name of the recording/track.
        artist_name: Name of the artist.
    """
    data = await _get(
        "/metadata/recording/",
        params={"recording_name": recording_name, "artist_name": artist_name},
    )
    results = data.get("payload", [])
    if isinstance(results, dict):
        results = [results]
    return [ListenBrainzMetadata(**r) for r in results]


# --- Labs: recording search ---


async def search_recordings(query: str, limit: int = 10) -> list[dict]:
    """Search for recordings using ListenBrainz Labs fuzzy search.

    Searches against MusicBrainz data with fuzzy matching.

    Args:
        query: Search query (e.g. "Daft Punk One More Time").
        limit: Maximum number of results.
    """
    data = await _get(
        "/recording-search/search",
        params={"q": query, "limit": min(limit, 50)},
        base=LISTENBRAINZ_LABS_BASE,
    )
    return data.get("recordings", data.get("results", []))
