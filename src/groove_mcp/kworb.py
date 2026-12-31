"""kworb.net charts for MCP — Spotify and Apple Music charts by country.

kworb publishes daily/weekly charts scraped from the streaming services, with
stream counts on Spotify pages and points on Apple Music pages. There is no API;
the pages are plain HTML tables, parsed here with the standard library. One request
per second, and answers are cached until midnight.

- Spotify per country: /spotify/country/{country}_{period}.html
- Apple Music songs:    /charts/apple_s/{country}.html, worldwide at /apple_songs/

Each kind of page has its own columns, so cells are found by the header of their column.
"""

import re

from pydantic import BaseModel, ConfigDict

from .cache import rest_of_day
from .errors import UpstreamUnavailableError
from .http import ApiClient

KWORB_BASE = "https://kworb.net"

_api = ApiClient("kworb", "kworb", KWORB_BASE, min_interval=1.0)

MAX_CHART = 500

_HEADER_RE = re.compile(r"<th(?:\s[^>]*)?>(.*?)</th>", re.S)
_ROW_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL_RE = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_ANCHOR_RE = re.compile(
    r'<a href="\.\./(?:artist|track)/([^"]+)\.html">(.*?)</a>', re.S
)

# Header of a column -> what it holds.
_COLUMNS = {
    "Pos": "rank",
    "P+": "change",
    "Artist and Title": "song",
    "Artist - Title": "song",
    "Days": "days",
    "Wks": "weeks",
    "Pk": "peak",
    "Streams": "daily",  # except on weekly pages
    "Pts": "daily",
    "7Day": "weekly",
    "Total": "total",
    "TPts": "total",  # in millions
}


class KworbChartEntry(BaseModel):
    """One row of a kworb chart page.

    `daily`/`weekly`/`total` hold the page's own unit: streams on Spotify pages,
    points on Apple Music pages. `days` or `weeks` is the time spent on the chart.
    """

    model_config = ConfigDict(populate_by_name=True)

    rank: int
    change: str | None = None
    artist: str = ""
    title: str = ""
    kworb_track: str | None = None  # slug of the track page on kworb
    peak: int | None = None
    days: int | None = None
    weeks: int | None = None
    daily: float | None = None
    weekly: float | None = None
    total: float | None = None


def _text(html: str) -> str:
    return _TAG_RE.sub("", html).strip()


def _num(value: str) -> float | None:
    value = value.replace(",", "").strip()
    if value in ("", "-"):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _int(value: str) -> int | None:
    number = _num(value)
    return None if number is None else int(number)


def _parse_song(cell: str) -> dict:
    anchors = _ANCHOR_RE.findall(cell)
    if len(anchors) >= 2:
        artist, title = _text(anchors[0][1]), _text(anchors[1][1])
        track_slug = anchors[1][0]
    else:
        text = _text(cell)
        artist, separator, title = text.partition(" - ")
        if not separator:
            artist, title = "", text
        track_slug = anchors[0][0] if anchors else None
    return {"artist": artist, "title": title, "kworb_track": track_slug}


def _parse_page(text: str) -> list[dict]:
    """First entries of a chart: the pages of totals have more than 10,000 rows.

    Raises when there is none, so that a maintenance page is not cached as a chart.
    """
    headers = [_text(h) for h in _HEADER_RE.findall(text)]
    columns = [_COLUMNS.get(h, "") for h in headers]
    if "weeks" in columns:
        columns = ["weekly" if c == "daily" else c for c in columns]
    entries: list[dict] = []
    for row in _ROW_RE.finditer(text):
        cells = dict(zip(columns, _CELL_RE.findall(row[1]), strict=False))
        if "song" not in cells:
            continue
        song = _parse_song(cells.pop("song"))
        values = {name: _text(cell) for name, cell in cells.items()}
        total = _num(values.get("total", ""))
        if total is not None and "TPts" in headers:
            total = round(total * 1_000_000)
        entries.append(
            {
                # The pages of totals are sorted, but have no ranks.
                "rank": _int(values.get("rank", "")) or len(entries) + 1,
                "change": values.get("change") or None,
                **song,
                "peak": _int(values.get("peak", "")),
                "days": _int(values.get("days", "")),
                "weeks": _int(values.get("weeks", "")),
                "daily": _num(values.get("daily", "")),
                "weekly": _num(values.get("weekly", "")),
                "total": total,
            }
        )
        if len(entries) == MAX_CHART:
            break
    if not entries:
        raise UpstreamUnavailableError("kworb returned a page without a chart")
    return entries


def _country(code: str, united_kingdom: str) -> str:
    """Country code in the pages of kworb, which do not agree on the United Kingdom."""
    code = code.strip().lower()
    return united_kingdom if code in ("gb", "uk") else code


async def spotify_chart(
    country: str, period: str = "daily", limit: int = 100
) -> list[KworbChartEntry]:
    """The Spotify chart of a country: daily, weekly, daily_totals or weekly_totals."""
    country = _country(country, "gb")
    if period not in ("daily", "weekly", "daily_totals", "weekly_totals"):
        raise ValueError(
            f"Invalid period {period!r}: daily, weekly, daily_totals or weekly_totals"
        )
    entries = await _api.get_text(
        f"/spotify/country/{country}_{period}.html",
        transform=_parse_page,
        ttl=rest_of_day,
        not_found=f"No kworb Spotify chart for {country!r} ({period})",
    )
    return [KworbChartEntry(**e) for e in entries[: max(1, min(limit, MAX_CHART))]]


async def apple_chart(
    country: str | None = None, limit: int = 100
) -> list[KworbChartEntry]:
    """The Apple Music songs chart: worldwide, or of a country (e.g. "fr", "us")."""
    path = (
        "/apple_songs/index.html"
        if not country
        else f"/charts/apple_s/{_country(country, 'uk')}.html"
    )
    entries = await _api.get_text(
        path,
        transform=_parse_page,
        ttl=rest_of_day,
        not_found=f"No kworb Apple Music chart for {country or 'the world'!r}",
    )
    return [KworbChartEntry(**e) for e in entries[: max(1, min(limit, MAX_CHART))]]
