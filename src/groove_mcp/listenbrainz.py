"""ListenBrainz metadata tools for MCP.

ListenBrainz is a free and open source music stats platform by MetaBrainz
Foundation (same organization as MusicBrainz).

- Native API at /1/ — user stats, sitewide stats, popularity, metadata
- Labs API — recording search and similar artists

No authentication required for what is used here.
API docs: https://listenbrainz.readthedocs.io/
"""

import asyncio
from collections.abc import Iterable
from typing import Any
from urllib.parse import quote

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from .cache import cached_items
from .config import settings
from .errors import NotFoundError
from .http import ApiClient
from .matching import track_score
from .musicbrainz import MusicBrainzArtist, MusicBrainzReleaseGroup, check_mbid

LISTENBRAINZ_API_BASE = "https://api.listenbrainz.org/1"
LISTENBRAINZ_LABS_BASE = "https://labs.api.listenbrainz.org"

# Dataset behind the "similar artists" of listenbrainz.org.
SIMILARITY_ALGORITHM = (
    "session_based_days_7500_session_300_contribution_5_threshold_10_limit_100"
    "_filter_True_skip_30"
)
MAX_RESULTS = 100
MAX_GENRES = 8
WEEK = 7 * 86400
MONTH = 30 * 86400
MIN_MATCH_SCORE = 0.6


def _auth_headers() -> dict[str, str]:
    if not settings.listenbrainz_token:
        return {}
    return {"Authorization": f"Token {settings.listenbrainz_token}"}


_api = ApiClient(
    "listenbrainz", "ListenBrainz", LISTENBRAINZ_API_BASE, headers=_auth_headers
)
_labs = ApiClient("listenbrainz_labs", "ListenBrainz Labs", LISTENBRAINZ_LABS_BASE)


class ListenBrainzBase(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class ListenBrainzArtistStat(ListenBrainzBase):
    artist_name: str
    artist_mbid: str | None = None
    listen_count: int | None = None


class ListenBrainzReleaseStat(ListenBrainzBase):
    release_name: str
    release_mbid: str | None = None
    artist_name: str | None = None
    listen_count: int | None = None


class ListenBrainzRecordingStat(ListenBrainzBase):
    recording_name: str | None = Field(
        None, validation_alias=AliasChoices("track_name", "recording_name")
    )
    recording_mbid: str | None = None
    artist_name: str | None = None
    artist_mbids: list[str] | None = None
    release_name: str | None = None
    listen_count: int | None = Field(
        None, validation_alias=AliasChoices("listen_count", "total_listen_count")
    )
    user_count: int | None = Field(
        None, validation_alias=AliasChoices("total_user_count", "user_count")
    )


class ListenBrainzUserStats(ListenBrainzBase):
    user_id: str
    total_listen_count: int | None = None
    total_artists: int | None = None
    total_releases: int | None = None
    total_recordings: int | None = None

    top_artists: list[ListenBrainzArtistStat] = []
    top_releases: list[ListenBrainzReleaseStat] = []
    top_recordings: list[ListenBrainzRecordingStat] = []


class ListenBrainzListen(ListenBrainzBase):
    listened_at: int | None = None  # Unix timestamp; missing for "playing now"
    track_name: str | None = None
    artist_name: str | None = None
    release_name: str | None = None
    recording_mbid: str | None = None


class ListenBrainzMetadata(ListenBrainzBase):
    recording_mbid: str
    recording_name: str | None = None
    artist_name: str | None = None
    artist_mbids: list[str] | None = None
    release_mbid: str | None = None
    release_name: str | None = None
    release_group_mbid: str | None = None
    year: int | None = None
    length: int | None = None  # milliseconds
    isrcs: list[str] | None = None
    tags: list[str] | None = None
    credits: list[dict] | None = None


class ListenBrainzArtist(MusicBrainzArtist):
    """What ListenBrainz copies from MusicBrainz, on servers of its own."""

    release_groups: list[MusicBrainzReleaseGroup]


class ListenBrainzSimilarArtist(ListenBrainzBase):
    name: str
    artist_mbid: str
    type: str | None = None
    comment: str | None = None
    score: int | None = None


class ListenBrainzSimilarRecording(ListenBrainzBase):
    recording_mbid: str
    recording_name: str | None = None
    artist_name: str | None = Field(None, alias="artist_credit_name")
    release_name: str | None = None
    score: int | None = None


# Dataset behind the "similar recordings" viewer of listenbrainz.org.
RECORDING_SIMILARITY_ALGORITHM = (
    "session_based_days_7500_session_300_contribution_5_threshold_15_limit_50"
    "_skip_30_top_n_listeners_1000"
)


def _count(limit: int) -> int:
    return max(1, min(limit, MAX_RESULTS))


def _user_path(prefix: str, username: str, suffix: str) -> str:
    return f"{prefix}/{quote(username, safe='')}/{suffix}"


async def _stats(scope: str, entity: str, limit: int, time_range: str) -> dict:
    """Payload of a stats endpoint, empty when nothing was computed (HTTP 204)."""
    data = await _api.get(
        f"/stats/{scope}/{entity}",
        {"count": _count(limit), "range": time_range},
        not_found="ListenBrainz user not found",
    )
    return (data or {}).get("payload", {})


def _user_scope(username: str) -> str:
    return f"user/{quote(username, safe='')}"


# --- User stats ---


async def get_user_stats(username: str, limit: int = 5) -> ListenBrainzUserStats:
    """Get a user's totals and all-time top artists, releases and recordings."""
    scope = _user_scope(username)
    listens, artists, releases, recordings = await asyncio.gather(
        _api.get(
            _user_path("/user", username, "listen-count"),
            not_found="ListenBrainz user not found",
        ),
        _stats(scope, "artists", limit, "all_time"),
        _stats(scope, "releases", limit, "all_time"),
        _stats(scope, "recordings", limit, "all_time"),
    )
    return ListenBrainzUserStats(
        user_id=username,
        total_listen_count=listens["payload"]["count"],
        total_artists=artists.get("total_artist_count"),
        total_releases=releases.get("total_release_count"),
        total_recordings=recordings.get("total_recording_count"),
        top_artists=artists.get("artists", []),
        top_releases=releases.get("releases", []),
        top_recordings=recordings.get("recordings", []),
    )


async def get_user_top_artists(
    username: str, limit: int = 10, time_range: str = "all_time"
) -> list[ListenBrainzArtistStat]:
    """Get a user's top artists."""
    payload = await _stats(_user_scope(username), "artists", limit, time_range)
    return [ListenBrainzArtistStat(**a) for a in payload.get("artists", [])]


async def get_user_top_tracks(
    username: str, limit: int = 10, time_range: str = "all_time"
) -> list[ListenBrainzRecordingStat]:
    """Get a user's top tracks."""
    payload = await _stats(_user_scope(username), "recordings", limit, time_range)
    return [ListenBrainzRecordingStat(**r) for r in payload.get("recordings", [])]


def _listen(data: dict) -> ListenBrainzListen:
    track = data.get("track_metadata") or {}
    mapping = track.get("mbid_mapping") or {}
    info = track.get("additional_info") or {}
    return ListenBrainzListen(
        listened_at=data.get("listened_at"),
        track_name=track.get("track_name"),
        artist_name=track.get("artist_name"),
        release_name=track.get("release_name"),
        recording_mbid=mapping.get("recording_mbid") or info.get("recording_mbid"),
    )


async def _listens(username: str, suffix: str, params: dict) -> list:
    data = await _api.get(
        _user_path("/user", username, suffix),
        params,
        cache=False,  # live data
        not_found="ListenBrainz user not found",
    )
    return [_listen(item) for item in data["payload"]["listens"]]


async def get_user_listening_now(username: str) -> ListenBrainzListen | None:
    """Get what a user is currently listening to, or None."""
    listens = await _listens(username, "playing-now", {})
    return listens[0] if listens else None


async def get_user_recent_listens(
    username: str, limit: int = 10
) -> list[ListenBrainzListen]:
    """Get a user's recent listening history."""
    return await _listens(username, "listens", {"count": _count(limit)})


# --- Sitewide stats ---


async def get_sitewide_top_artists(
    limit: int = 10, time_range: str = "this_week"
) -> list[ListenBrainzArtistStat]:
    """Get the most listened artists across all of ListenBrainz."""
    payload = await _stats("sitewide", "artists", limit, time_range)
    return [ListenBrainzArtistStat(**a) for a in payload.get("artists", [])]


async def get_sitewide_top_tracks(
    limit: int = 10, time_range: str = "this_week"
) -> list[ListenBrainzRecordingStat]:
    """Get the most listened tracks across all of ListenBrainz."""
    payload = await _stats("sitewide", "recordings", limit, time_range)
    return [ListenBrainzRecordingStat(**r) for r in payload.get("recordings", [])]


# --- Discovery ---


async def get_artist_top_recordings(
    artist_mbid: str, limit: int = 10
) -> list[ListenBrainzRecordingStat]:
    """Get an artist's most listened recordings across ListenBrainz."""
    data = await _api.get(
        f"/popularity/top-recordings-for-artist/{check_mbid(artist_mbid)}",
        # The API returns the whole catalog, sorted; it is too big to cache.
        transform=lambda items: (items or [])[:MAX_RESULTS],
        ttl=86400,
    )
    return [ListenBrainzRecordingStat(**r) for r in data[: _count(limit)]]


async def get_similar_artists(
    artist_mbid: str, limit: int = 10
) -> list[ListenBrainzSimilarArtist]:
    """Get artists often played in the same sessions as the given one."""
    mbid = check_mbid(artist_mbid)
    data = await _labs.get(
        "/similar-artists/json",
        {"artist_mbids": mbid, "algorithm": SIMILARITY_ALGORITHM},
        ttl=MONTH,
    )
    others = [a for a in data or [] if a.get("artist_mbid") != mbid]
    return [ListenBrainzSimilarArtist(**a) for a in others[: _count(limit)]]


async def get_similar_recordings(
    recording_mbid: str, limit: int = 10
) -> list[ListenBrainzSimilarRecording]:
    """Get recordings often played in the same sessions as the given one (track-level)."""
    mbid = check_mbid(recording_mbid)
    data = await _labs.get(
        "/similar-recordings/json",
        {"recording_mbids": mbid, "algorithm": RECORDING_SIMILARITY_ALGORITHM},
        transform=lambda items: (items or [])[:MAX_RESULTS],
        ttl=MONTH,
    )
    others = [r for r in data or [] if r.get("recording_mbid") != mbid]
    return [ListenBrainzSimilarRecording(**r) for r in others[: _count(limit)]]


async def get_listeners(artist_mbids: Iterable[str]) -> dict[str, int]:
    """Number of ListenBrainz users who played each artist, in a single request.

    An artist is only missing when ListenBrainz does not answer.
    """

    async def fetch(mbids: list[str]) -> dict[str, int]:
        data = await _api.post("/popularity/artist", {"artist_mbids": mbids})
        counts = {a["artist_mbid"]: a.get("total_user_count") for a in data or []}
        return {mbid: counts.get(mbid) or 0 for mbid in mbids}

    listeners, _ = await cached_items(
        "listenbrainz", "/listeners", artist_mbids, fetch, ttl=lambda _: MONTH
    )
    return listeners


# --- Metadata lookup ---


def _trim_artist(data: Any) -> dict:
    """An artist in the shape of MusicBrainz, which has more: country, aliases..."""
    if not data:
        raise NotFoundError("ListenBrainz does not know this artist")
    artist = data[0]
    tags = (artist.get("tag") or {}).get("artist") or []
    genres = sorted(
        (t for t in tags if t.get("genre_mbid")), key=lambda t: -(t.get("count") or 0)
    )
    years = {"begin": artist.get("begin_year"), "end": artist.get("end_year")}
    return {
        "id": artist["artist_mbid"],
        "name": artist["name"],
        "type": artist.get("type"),
        "area": artist.get("area"),
        "life_span": {k: str(year) for k, year in years.items() if year} or None,
        "genres": [t["tag"] for t in genres[:MAX_GENRES]] or None,
        "links": {k: [url] for k, url in (artist.get("rels") or {}).items()} or None,
        "release_groups": sorted(
            (
                {
                    "id": g["mbid"],
                    "title": g["name"],
                    "primary_type": g.get("type"),
                    "secondary_types": g.get("secondary_types"),
                    "first_release_date": g.get("date"),
                }
                for g in artist.get("release_group") or []
            ),
            key=lambda g: g["first_release_date"] or "9999",
        ),
    }


async def get_artist(artist_mbid: str) -> ListenBrainzArtist:
    """An artist and its discography. Without a token, it may be refused."""
    data = await _api.get(
        "/metadata/artist/",
        {
            "artist_mbids": check_mbid(artist_mbid),
            "inc": "artist tag release_group",
        },
        transform=_trim_artist,
        ttl=WEEK,
    )
    return ListenBrainzArtist(**data)


async def find_song(artist_name: str, recording_name: str) -> tuple[str, list[str]]:
    """Title and artist MBIDs of the closest song. It takes a token.

    It may be a remix with the MBID of who made it, even under the name of the artist.
    """
    data = await _api.get(
        "/metadata/lookup/",
        {"artist_name": artist_name, "recording_name": recording_name},
        ttl=WEEK,
    )
    data = data or {}
    return data.get("recording_name") or "", data.get("artist_mbids") or []


async def search_recordings(query: str, limit: int = 10) -> list[dict]:
    """Search MusicBrainz recordings with ListenBrainz Labs' fuzzy search.

    Args:
        query: Search query (e.g. "Daft Punk One More Time").
        limit: Maximum number of results.
    """
    data = await _labs.get("/recording-search/json", {"query": query})
    return (data or [])[: _count(limit)]


async def get_metadata_for_recording(
    recording_name: str, artist_name: str
) -> ListenBrainzMetadata | None:
    """Find a recording by name and return its MBIDs, tags and credits.

    The API can only do this lookup by name with a token, hence the detour by
    the search, which needs none.
    """
    candidates = await search_recordings(f"{artist_name} {recording_name}", 25)

    def score(item: dict) -> float:
        return track_score(
            recording_name,
            artist_name,
            item["recording_name"],
            item["artist_credit_name"],
        )

    best = max(candidates, key=score, default=None)
    if best is None or score(best) < MIN_MATCH_SCORE:
        return None

    mbid = best["recording_mbid"]
    data = await _api.get(
        "/metadata/recording/",
        {"recording_mbids": mbid, "inc": "artist tag release"},
        ttl=WEEK,
    )
    # The API may answer with the MBID this one was merged into.
    entry = next(iter((data or {}).values()), {})
    recording, release = entry.get("recording", {}), entry.get("release", {})
    artist, tags = entry.get("artist", {}), entry.get("tag", {})
    ranked = sorted(tags.get("recording", []), key=lambda t: -t.get("count", 0))
    return ListenBrainzMetadata(
        recording_mbid=mbid,
        recording_name=recording.get("name") or best["recording_name"],
        artist_name=artist.get("name") or best["artist_credit_name"],
        artist_mbids=[a["artist_mbid"] for a in artist.get("artists", [])] or None,
        release_mbid=release.get("mbid") or best.get("release_mbid"),
        release_name=release.get("name") or best.get("release_name"),
        release_group_mbid=release.get("release_group_mbid"),
        year=release.get("year"),
        length=recording.get("length"),
        isrcs=recording.get("isrcs"),
        tags=[t["tag"] for t in ranked[:10]] or None,
        credits=[
            {"role": r["type"], "name": r["artist_name"], "mbid": r["artist_mbid"]}
            for r in recording.get("rels", [])
        ]
        or None,
    )
