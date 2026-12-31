"""Shazam charts and track info for MCP, without an API key.

Shazam serves its charts as CSV, and track details as JSON on the endpoints its
own web player uses:
- charts: https://www.shazam.com/services/charts/csv/top-200/world/ (also per genre)
- track:  https://amp.shazam.com/discovery/v5/{lang}/{country}/iphone/-/track/{id}

No authentication is required, but the service rate limits aggressively, so one
request per second is enforced here. Charts are cached until midnight.
"""

import csv
import io
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .cache import rest_of_day
from .errors import GrooveError, UpstreamUnavailableError
from .http import ApiClient

SHAZAM_WWW = "https://www.shazam.com"
SHAZAM_AMP = "https://amp.shazam.com"

# One request per second: Shazam answers 429 past that.
_charts = ApiClient("shazam", "Shazam", SHAZAM_WWW, min_interval=1.0)
_api = ApiClient("shazam", "Shazam", SHAZAM_AMP, min_interval=1.0)

MAX_CHART = 200


class ShazamChartEntry(BaseModel):
    rank: int
    artist: str
    title: str


class ShazamTrack(BaseModel):
    """What Shazam knows about a track, keyed by its Shazam track id."""

    model_config = ConfigDict(populate_by_name=True)

    key: str | None = None
    title: str | None = None
    artist: str | None = Field(None, alias="subtitle")
    isrc: str | None = None
    album_apple_id: str | None = Field(None, alias="albumadamid")
    genres: list[str] = []
    artists: list[str] = []
    cover: str | None = None  # from images.coverart
    url: str | None = None  # Shazam page
    links: dict[str, str] = {}  # streaming services, from hub actions


def _parse_chart_csv(text: str) -> list[dict]:
    """Parse the chart CSV: a BOM, a blank line, a quoted caption, then the header."""
    rows = []
    started = False
    for row in csv.reader(io.StringIO(text)):
        if not started:
            started = row == ["Rank", "Artist", "Title"]
            continue
        if len(row) == 3 and row[0].strip().isdigit():
            rows.append(
                {"rank": int(row[0]), "artist": row[1].strip(), "title": row[2].strip()}
            )
    if not started:  # another page than a chart, which must not be cached
        raise UpstreamUnavailableError("Shazam returned a page without a chart")
    return rows


def _chart_path(genre: str | None) -> str:
    # Only the world charts are still served as CSV: per-country and per-city
    # CSV paths answer 404 now.
    if genre:
        return f"/services/charts/csv/genre/world/{genre}/"
    return "/services/charts/csv/top-200/world/"


async def get_chart(
    genre: str | None = None, limit: int = 50
) -> list[ShazamChartEntry]:
    """The Shazam world chart, overall or for one genre ("pop", "k-pop"...)."""
    genre = genre.strip().lower().replace(" ", "-") if genre else None
    entries = await _charts.get_text(
        _chart_path(genre),
        transform=_parse_chart_csv,
        ttl=rest_of_day,
        not_found=f"No Shazam chart for genre {genre!r}"
        if genre
        else "No Shazam world chart",
    )
    return [ShazamChartEntry(**e) for e in entries[: max(1, min(limit, MAX_CHART))]]


def _links(hub: dict) -> dict[str, str]:
    """Streaming links of the track, from the hub options/providers actions."""
    links: dict[str, str] = {}

    def add(uri: str) -> None:
        if not uri:
            return
        service = None
        if "open.spotify.com" in uri or uri.startswith("spotify:"):
            service = "spotify"
        elif "deezer.com" in uri or uri.startswith("deezer"):
            service = "deezer"
        elif "music.apple.com" in uri:
            service = "apple_music"
        elif "youtube.com" in uri or "youtu.be" in uri:
            service = "youtube"
        if service and (service not in links or uri.startswith("http")):
            links[service] = uri

    for group in (hub.get("options") or [], hub.get("providers") or []):
        for item in group:
            for action in item.get("actions") or []:
                add(action.get("uri", ""))
    return links


def _trim_track(data: Any) -> dict:
    hub = data.get("hub") or {}
    links = _links(hub)
    genres = (data.get("genres") or {}).get("primary")
    return {
        "key": data.get("key"),
        "title": data.get("title"),
        "subtitle": data.get("subtitle"),
        "isrc": data.get("isrc"),
        "albumadamid": data.get("albumadamid"),
        "genres": [genres] if genres else [],
        "artists": [a.get("name") for a in data.get("artists") or [] if a.get("name")],
        "cover": (data.get("images") or {}).get("coverart"),
        "url": data.get("url"),
        "links": links,
    }


async def get_track(
    track_id: int, country: str = "US", lang: str = "en-US"
) -> ShazamTrack:
    """Shazam track details by Shazam track id (the number in shazam.com/track/...)."""
    country = country.strip().upper()  # HTTP 400 in lower case
    path = f"/discovery/v5/{lang}/{country}/iphone/-/track/{track_id}"

    def check(data: Any) -> None:
        if not (data or {}).get("key"):
            raise GrooveError(f"Shazam returned no data for track {track_id}")

    data = await _api.get(
        path,
        {"shazamapiversion": "v3", "video": "v3"},
        check=check,
        transform=_trim_track,
        ttl=86400,  # unlike the charts, a track hardly changes
        not_found=f"No Shazam track {track_id}",
    )
    return ShazamTrack(**data)
