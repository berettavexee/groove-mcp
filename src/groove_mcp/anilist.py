"""AniList for MCP — anime and manga metadata, no key.

AniList exposes a public GraphQL API at https://graphql.anilist.co; it requires
POST (GET answers 404) and allows 30 requests per minute without a key, so one request
every 2.1 s is enforced here. Answers are cached for a day.
Docs: https://docs.anilist.co/
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .errors import GrooveError
from .http import ApiClient

ANILIST_BASE = "https://graphql.anilist.co"

# The documentation says 90 requests per minute, but the answers (X-RateLimit-Limit) 30.
_api = ApiClient("anilist", "AniList", ANILIST_BASE, min_interval=2.1)

MAX_RESULTS = 50

_SEARCH_QUERY = """\
query ($search: String, $type: MediaType, $perPage: Int) {
  Page(perPage: $perPage) {
    media(search: $search, type: $type) {
      id idMal
      title { romaji native english }
      synonyms
      episodes chapters
      status format
      season seasonYear
      meanScore popularity
      genres
      tags { name rank }
      studios { nodes { name } }
    }
  }
}
"""

_MEDIA_QUERY = """\
query ($id: Int) {
  Media(id: $id) {
    id idMal
    title { romaji native english }
    synonyms
    episodes chapters
    status format
    season seasonYear
    meanScore popularity
    genres
    tags { name rank }
    studios { nodes { name } }
    staff { edges { role node { name { full } } } }
    relations { edges { relationType node { id type title { romaji } } } }
  }
}
"""


class AnilistTitle(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    romaji: str | None = None
    native: str | None = None
    english: str | None = None


class AnilistRelation(BaseModel):
    relation: str | None = None
    id: int | None = None
    type: str | None = None
    title: str | None = None


class AnilistMedia(BaseModel):
    """One anime or manga, as AniList describes it."""

    model_config = ConfigDict(populate_by_name=True)

    id: int
    id_mal: int | None = Field(None, alias="idMal")
    title: AnilistTitle = Field(default_factory=AnilistTitle)
    synonyms: list[str] = []
    episodes: int | None = None
    chapters: int | None = None
    status: str | None = None
    format: str | None = None
    season: str | None = None
    season_year: int | None = Field(None, alias="seasonYear")
    mean_score: int | None = Field(None, alias="meanScore")
    popularity: int | None = None
    genres: list[str] = []
    tags: list[str] = []
    studios: list[str] = []
    staff: list[str] = []  # "Name (Role)"
    relations: list[AnilistRelation] = []


def _check(data: Any) -> None:
    """Raise on GraphQL errors, which may come with HTTP 200."""
    errors = (data or {}).get("errors")
    if errors:
        message = (
            errors[0].get("message") if isinstance(errors[0], dict) else str(errors[0])
        )
        raise GrooveError(f"AniList: {message}")


async def _graphql(query: str, variables: dict[str, Any]) -> Any:
    """Run a GraphQL query, cached by its text and its variables."""
    data = await _api.post(
        "", {"query": query, "variables": variables}, check=_check, cache=True
    )
    return (data or {}).get("data")


def _parse_media(item: dict) -> AnilistMedia:
    tags = [t.get("name") for t in item.get("tags") or [] if t.get("name")]
    return AnilistMedia(
        id=item["id"],
        idMal=item.get("idMal"),
        title=AnilistTitle(**(item.get("title") or {})),
        synonyms=item.get("synonyms") or [],
        episodes=item.get("episodes"),
        chapters=item.get("chapters"),
        status=item.get("status"),
        format=item.get("format"),
        season=item.get("season"),
        seasonYear=item.get("seasonYear"),
        meanScore=item.get("meanScore"),
        popularity=item.get("popularity"),
        genres=item.get("genres") or [],
        tags=tags,
        studios=[
            s.get("name")
            for s in (item.get("studios") or {}).get("nodes") or []
            if s.get("name")
        ],
        staff=[
            f"{e.get('node', {}).get('name', {}).get('full')} ({e.get('role')})"
            for e in (item.get("staff") or {}).get("edges") or []
        ],
        relations=[
            AnilistRelation(
                relation=e.get("relationType"),
                id=(e.get("node") or {}).get("id"),
                type=(e.get("node") or {}).get("type"),
                title=((e.get("node") or {}).get("title") or {}).get("romaji"),
            )
            for e in (item.get("relations") or {}).get("edges") or []
        ],
    )


async def search(
    query: str, media_type: str = "ANIME", limit: int = 10
) -> list[AnilistMedia]:
    """Search AniList for anime or manga ("ANIME" or "MANGA")."""
    media_type = media_type.strip().upper()
    if media_type not in ("ANIME", "MANGA"):
        raise ValueError(f"Invalid media type {media_type!r}: ANIME or MANGA")
    data = await _graphql(
        _SEARCH_QUERY,
        {
            "search": query,
            "type": media_type,
            "perPage": max(1, min(limit, MAX_RESULTS)),
        },
    )
    return [
        _parse_media(m) for m in ((data or {}).get("Page") or {}).get("media") or []
    ]


async def get_media(media_id: int) -> AnilistMedia:
    """One anime or manga by its AniList id, with staff and relations."""
    data = await _graphql(_MEDIA_QUERY, {"id": media_id})
    media = (data or {}).get("Media")
    if not media:
        raise GrooveError(f"No AniList media with id {media_id}")
    return _parse_media(media)
