"""MusicBrainz metadata tools for MCP.

MusicBrainz is an open music encyclopedia. No authentication required.
Rate limit: 1 request per second (enforced by the API).
API docs: https://musicbrainz.org/doc/MusicBrainz_API
"""

import httpx
from pydantic import BaseModel, ConfigDict

from .cache import cached_get
from .config import settings

MUSICBRAINZ_API_BASE = "https://musicbrainz.org/ws/2"
USER_AGENT = "groove-mcp/0.1.0 (https://github.com/berettavexee/groove-mcp)"


def _to_kebab(s: str) -> str:
    """Convert snake_case to kebab-case for MusicBrainz JSON fields."""
    return s.replace("_", "-")


class MusicBrainzBase(BaseModel):
    model_config = ConfigDict(
        alias_generator=_to_kebab,
        populate_by_name=True,
    )


class MusicBrainzRecording(MusicBrainzBase):
    id: str  # MBID
    title: str
    length: int | None = None  # milliseconds
    disambiguation: str | None = None
    isrcs: list[str] | None = None

    artist_credit: list[dict] | None = None
    releases: list[dict] | None = None


class MusicBrainzRelease(MusicBrainzBase):
    id: str  # MBID
    title: str
    date: str | None = None
    country: str | None = None
    status: str | None = None  # Official, Promotion, Bootleg...
    disambiguation: str | None = None
    barcode: str | None = None

    artist_credit: list[dict] | None = None
    label_info: list[dict] | None = None
    media: list[dict] | None = None


class MusicBrainzArtist(MusicBrainzBase):
    id: str  # MBID
    name: str
    sort_name: str | None = None
    disambiguation: str | None = None
    type: str | None = None  # Person, Group, Orchestra...
    gender: str | None = None
    country: str | None = None
    life_span: dict | None = None

    begin_area: dict | None = None
    area: dict | None = None


class MusicBrainzLabel(MusicBrainzBase):
    id: str  # MBID
    name: str
    disambiguation: str | None = None
    type: str | None = None
    country: str | None = None


class MusicBrainzSearchResult(MusicBrainzBase):
    count: int
    offset: int
    recordings: list[dict] | None = None
    releases: list[dict] | None = None
    artists: list[dict] | None = None
    labels: list[dict] | None = None


async def _get(
    entity: str, mbid: str | None = None, params: dict | None = None
) -> dict:
    """Make a GET request to the MusicBrainz API (with caching)."""
    url = f"{MUSICBRAINZ_API_BASE}/{entity}"
    if mbid:
        url = f"{url}/{mbid}"

    cache_params = {"entity": entity, "mbid": mbid, **(params or {})}

    async def _fetch() -> dict:
        headers = {"User-Agent": USER_AGENT}
        default_params = {"fmt": "json"}
        if params:
            default_params.update(params)

        async with httpx.AsyncClient() as client:
            resp = await client.get(url, params=default_params, headers=headers)
            resp.raise_for_status()
            return resp.json()

    if not settings.cache_enabled:
        return await _fetch()

    return await cached_get("musicbrainz", url, cache_params, _fetch)


async def search_recordings(query: str, limit: int = 25) -> MusicBrainzSearchResult:
    """Search MusicBrainz for recordings (tracks).

    Query syntax: https://musicbrainz.org/doc/Indexed_Search_Syntax
    Examples: 'recording:"One More Time" AND artist:"Daft Punk"',
              'isrc:GBDUW0000053'
    """
    data = await _get("recording", params={"query": query, "limit": min(limit, 100)})
    return MusicBrainzSearchResult(**data)


async def search_releases(query: str, limit: int = 25) -> MusicBrainzSearchResult:
    """Search MusicBrainz for releases (albums)."""
    data = await _get("release", params={"query": query, "limit": min(limit, 100)})
    return MusicBrainzSearchResult(**data)


async def search_artists(query: str, limit: int = 25) -> MusicBrainzSearchResult:
    """Search MusicBrainz for artists."""
    data = await _get("artist", params={"query": query, "limit": min(limit, 100)})
    return MusicBrainzSearchResult(**data)


async def get_recording(
    mbid: str, inc: list[str] | None = None
) -> MusicBrainzRecording:
    """Get a recording by MBID.

    Args:
        mbid: MusicBrainz recording ID.
        inc: Includes — e.g. ["artists", "releases", "isrcs", "artist-credits"].
    """
    params = {}
    if inc:
        params["inc"] = "+".join(inc)
    data = await _get("recording", mbid, params)
    return MusicBrainzRecording(**data)


async def get_release(mbid: str, inc: list[str] | None = None) -> MusicBrainzRelease:
    """Get a release by MBID.

    Args:
        mbid: MusicBrainz release ID.
        inc: Includes — e.g. ["artists", "labels", "recordings", "release-groups"].
    """
    params = {}
    if inc:
        params["inc"] = "+".join(inc)
    data = await _get("release", mbid, params)
    return MusicBrainzRelease(**data)


async def get_artist(mbid: str, inc: list[str] | None = None) -> MusicBrainzArtist:
    """Get an artist by MBID.

    Args:
        mbid: MusicBrainz artist ID.
        inc: Includes — e.g. ["aliases", "tags", "ratings", "url-rels"].
    """
    params = {}
    if inc:
        params["inc"] = "+".join(inc)
    data = await _get("artist", mbid, params)
    return MusicBrainzArtist(**data)


async def get_release_by_isrc(isrc: str) -> list[dict]:
    """Find recordings by ISRC code.

    ISRC is the international standard recording code — useful for
    cross-referencing with Deezer/Spotify data.
    """
    data = await _get("recording", params={"query": f"isrc:{isrc}"})
    return data.get("recordings", [])
