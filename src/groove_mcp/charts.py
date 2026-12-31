"""The songs of the moment: the charts of several services, merged into one.

Each service has its own public, and may be down. A song near the top of a chart stays
there, and those that several charts have come forward.
"""

import asyncio
import re
from collections.abc import Awaitable
from typing import NamedTuple

from . import apple, kworb, shazam
from .errors import GrooveError
from .http import time_limit
from .matching import normalize

WORLD = "world"
SOURCES = ("Spotify", "Apple Music", "Shazam")
SIZE = 100  # songs read in each chart
HEAD = 10  # the higher, the less the first places count
CHART_SECONDS = 12.0

_COUNTRY = re.compile(r"[a-z]{2}")
_OTHERS = re.compile(r",\s+|\s+&\s+")


class Hit(NamedTuple):
    title: str
    names: tuple[str, ...]  # its first artist, then all of them if there are others


class Chart(NamedTuple):
    hits: list[Hit]  # the most popular first
    sources: list[str]
    failed: list[str]


def check_place(place: str) -> str:
    """Country code of a chart, or "world"."""
    code = place.strip().lower()
    code = {"global": WORLD, "uk": "gb"}.get(code, code)
    if code != WORLD and not _COUNTRY.fullmatch(code):
        raise ValueError(
            f'chart must be "world" or a country code such as "fr" or "us": {place!r}'
        )
    return code


async def _apple(country: str) -> list[tuple[str, str]]:
    chart = await apple.chart_songs(country, SIZE)
    return [(e.artist_name, e.name) for e in chart["entries"]]


async def _rows(
    call: Awaitable[list[kworb.KworbChartEntry] | list[shazam.ShazamChartEntry]],
) -> list[tuple[str, str]]:
    return [(e.artist, e.title) for e in await call]


def _merge(charts: list[list[tuple[str, str]]]) -> list[Hit]:
    """Services do not name the same artists: only the first one is compared."""
    scores: dict[tuple[str, str], float] = {}
    hits: dict[tuple[str, str], Hit] = {}
    for chart in charts:
        seen = set()
        for rank, (artist, title) in enumerate(chart, 1):
            first = _OTHERS.split(artist, maxsplit=1)[0]
            key = normalize(first), normalize(title)
            if key in seen:  # two versions of a song
                continue
            seen.add(key)
            scores[key] = scores.get(key, 0) + 1 / (HEAD + rank)
            hits.setdefault(key, Hit(title, tuple(dict.fromkeys((first, artist)))))
    return [hits[key] for key in sorted(scores, key=lambda k: -scores[k])]


async def get_chart(place: str) -> Chart:
    """The songs of the day in a country, or in the world."""
    code = check_place(place)
    calls = (
        {
            "Spotify": _rows(kworb.spotify_chart("global", "daily", SIZE)),
            "Apple Music": _rows(kworb.apple_chart(None, SIZE)),
            "Shazam": _rows(shazam.get_chart(None, SIZE)),  # only for the world
        }
        if code == WORLD
        else {
            "Spotify": _rows(kworb.spotify_chart(code, "daily", SIZE)),
            "Apple Music": _apple(code),
        }
    )
    with time_limit(CHART_SECONDS):
        answers = await asyncio.gather(*calls.values(), return_exceptions=True)
    found: dict[str, list[tuple[str, str]]] = {}
    failed: dict[str, str] = {}
    for source, answer in zip(calls, answers, strict=True):
        if isinstance(answer, GrooveError):
            failed[source] = str(answer)
        elif isinstance(answer, BaseException):
            raise answer
        else:
            found[source] = answer
    if not found:
        raise GrooveError(f"No chart for {place!r}: {'; '.join(failed.values())}")
    return Chart(_merge(list(found.values())), list(found), list(failed))
