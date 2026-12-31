"""Apple Music RSS charts for MCP.

Apple publishes its daily most-played charts as public RSS/JSON feeds, one per
country, without authentication:
https://rss.marketingtools.apple.com/api/v2/{country}/music/most-played/{n}/{kind}.json

Feeds are updated daily, so answers are cached until midnight.
Docs: https://rss.marketingtools.apple.com/
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .cache import rest_of_day
from .errors import UpstreamUnavailableError
from .http import ApiClient

APPLE_RSS_BASE = "https://rss.marketingtools.apple.com/api/v2"

_api = ApiClient("apple", "Apple Music charts", APPLE_RSS_BASE)

MAX_CHART = 100  # the largest feed Apple serves: it answers HTTP 500 past that


class AppleChartEntry(BaseModel):
    """One song or album of an Apple Music chart."""

    model_config = ConfigDict(populate_by_name=True)

    id: str
    name: str
    artist_name: str = Field(alias="artistName")
    artist_id: str | None = Field(None, alias="artistId")
    url: str | None = None  # Apple Music page, with the track id for songs
    artwork: str | None = Field(None, alias="artworkUrl100")
    release_date: str | None = Field(None, alias="releaseDate")
    genres: list[str] = []
    advisory: str | None = Field(None, alias="contentAdvisoryRating")


_ENTRY_FIELDS = (
    "id",
    "name",
    "artistName",
    "artistId",
    "url",
    "artworkUrl100",
    "releaseDate",
    "contentAdvisoryRating",
)


def _check(data: Any) -> None:
    """Raise when there is no feed, so that an empty chart is not cached."""
    if not (data or {}).get("feed"):
        raise UpstreamUnavailableError("Apple Music charts returned no feed")


def _trim_feed(data: Any) -> dict:
    feed = (data or {}).get("feed") or {}
    results = []
    for item in feed.get("results") or []:
        entry = {k: item[k] for k in _ENTRY_FIELDS if k in item}
        entry["genres"] = [
            g.get("name") for g in item.get("genres") or [] if g.get("name")
        ]
        results.append(entry)
    return {
        "title": feed.get("title"),
        "country": feed.get("country"),
        "updated": feed.get("updated"),
        "results": results,
    }


def _parse(trimmed: dict, kind: str, limit: int) -> dict:
    entries = [AppleChartEntry(**e) for e in trimmed["results"]]
    return {
        "chart": trimmed.get("title"),
        "country": trimmed.get("country"),
        "updated": trimmed.get("updated"),
        "kind": kind,
        "entries": entries[: max(1, min(limit, MAX_CHART))],
    }


async def chart(kind: str, country: str = "US", limit: int = 100) -> dict:
    """The Apple Music most-played chart of a country, "songs" or "albums"."""
    country = country.strip().lower() or "us"
    # Always the whole chart, which is then the same cache entry for every limit.
    data = await _api.get(
        f"/{country}/music/most-played/{MAX_CHART}/{kind}.json",
        check=_check,
        transform=_trim_feed,
        ttl=rest_of_day,
        not_found=f"No Apple Music {kind} chart for country {country!r}",
    )
    return _parse(data, kind, limit)


async def chart_songs(country: str = "US", limit: int = 100) -> dict:
    """The most-played songs on Apple Music in a country, today."""
    return await chart("songs", country, limit)


async def chart_albums(country: str = "US", limit: int = 100) -> dict:
    """The most-played albums on Apple Music in a country, today."""
    return await chart("albums", country, limit)
