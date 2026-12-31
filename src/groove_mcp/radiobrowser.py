"""Radio Browser for MCP — the community directory of internet radio stations.

radio-browser.info is an open, key-less API of 50,000+ stations worldwide with
their stream URLs, tags and votes. It asks only for a descriptive User-Agent.
Answers change slowly: cached for a day.
API docs: https://api.radio-browser.info/
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from . import __version__
from .http import ApiClient

RADIO_BROWSER_BASE = "https://de1.api.radio-browser.info"
USER_AGENT = f"groove-mcp/{__version__} (https://github.com/berettavexee/groove-mcp)"

_api = ApiClient(
    "radiobrowser",
    "Radio Browser",
    RADIO_BROWSER_BASE,
    min_interval=0.5,
    user_agent=USER_AGENT,
)

MAX_RESULTS = 100


class RadioStation(BaseModel):
    """One internet radio station."""

    model_config = ConfigDict(populate_by_name=True)

    uuid: str = Field(alias="stationuuid")
    name: str
    country: str | None = None
    country_code: str | None = Field(None, alias="countrycode")
    state: str | None = None
    tags: list[str] = []
    url: str | None = None  # stream URL
    homepage: str | None = None
    favicon: str | None = None
    votes: int | None = None
    codec: str | None = None
    bitrate: int | None = None


_STATION_FIELDS = (
    "stationuuid",
    "name",
    "country",
    "countrycode",
    "state",
    "url",
    "homepage",
    "favicon",
    "votes",
    "codec",
    "bitrate",
)


def _trim(data: Any) -> list[dict]:
    stations = []
    for s in data or []:
        station = {k: s[k] for k in _STATION_FIELDS if k in s}
        station["tags"] = [t for t in (s.get("tags") or "").split(",") if t]
        stations.append(station)
    return stations


async def search_stations(
    name: str | None = None,
    tag: str | None = None,
    country_code: str | None = None,
    limit: int = 25,
    order: str = "votes",
) -> list[RadioStation]:
    """Search radio stations by name, tag or country; most voted first by default."""
    params: dict[str, Any] = {
        "limit": max(1, min(limit, MAX_RESULTS)),
        "order": order,
        "reverse": "true",
        "hidebroken": "true",
    }
    if name:
        params["name"] = name
    if tag:
        params["tag"] = tag.strip().lower()  # tags are in lower case, and compared so
    if country_code:
        params["countrycode"] = country_code.strip().upper()
    data = await _api.get("/json/stations/search", params, transform=_trim)
    return [RadioStation(**s) for s in data]
