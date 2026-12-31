"""The songs of the moment: the charts of several services, merged into one.

Each service has its own public, and may be down. A song near the top of a chart stays
there, and those that several charts have come forward.
"""

import asyncio
import logging
import re
from collections.abc import Awaitable
from typing import NamedTuple

from . import apple, itunes, kworb, shazam
from .errors import GrooveError
from .http import time_limit
from .matching import Song, is_latin, normalize

logger = logging.getLogger(__name__)

WORLD = "world"
SOURCES = ("Spotify", "Apple Music", "Shazam")
SIZE = 100  # songs read in each chart
HEAD = 10  # the higher, the less the first places count
CHART_SECONDS = 12.0
LATIN_SECONDS = 5.0
MAX_SEARCHED = 10  # songs, as Apple allows about 20 requests per minute

_COUNTRY = re.compile(r"[a-z]{2}")
_OTHERS = re.compile(r",\s+|\s+&\s+")


class Row(NamedTuple):
    artist: str
    title: str
    latin: Song | None = None  # artist and title in the Latin alphabet, if known


class Hit(NamedTuple):
    title: str
    names: tuple[str, ...]  # its first artist, then all of them if there are others
    latin: Song | None = None

    def spellings(self) -> list[Song]:
        """Artists and titles to look for, the most likely on Deezer first."""
        own = [(name, self.title) for name in self.names]
        if self.latin is None:
            return own
        artist, title = self.latin
        return [(_first(artist), title), *own]


class Chart(NamedTuple):
    hits: list[Hit]  # the most popular first
    sources: list[str]
    failed: list[str]


def _first(artist: str) -> str:
    return _OTHERS.split(artist, maxsplit=1)[0]


def check_place(place: str) -> str:
    """Country code of a chart, or "world"."""
    code = place.strip().lower()
    code = {"global": WORLD, "uk": "gb"}.get(code, code)
    if code != WORLD and not _COUNTRY.fullmatch(code):
        raise ValueError(
            f'chart must be "world" or a country code such as "fr" or "us": {place!r}'
        )
    return code


async def _apple(country: str) -> list[Row]:
    """Deezer often has the Latin titles of Japanese songs only, unlike Apple Music."""
    songs = (await apple.chart_songs(country, SIZE))["entries"]
    latin: dict[str, Song] = {}
    if foreign := [s.id for s in songs if not is_latin(s.artist_name + s.name)]:
        try:
            latin = await itunes.get_latin_names(foreign)
        except GrooveError as exc:
            logger.warning("No Latin titles for the chart of %s: %s", country, exc)
    return [Row(s.artist_name, s.name, latin.get(s.id)) for s in songs]


async def _rows(
    call: Awaitable[list[kworb.KworbChartEntry] | list[shazam.ShazamChartEntry]],
) -> list[Row]:
    return [Row(e.artist, e.title) for e in await call]


def _merge(charts: list[list[Row]]) -> list[Hit]:
    """Services do not name the same artists: only the first one is compared."""
    scores: dict[tuple[str, str], float] = {}
    hits: dict[tuple[str, str], Hit] = {}
    for chart in charts:
        seen = set()
        for rank, (artist, title, latin) in enumerate(chart, 1):
            first = _first(artist)
            artists, songs = [first], [title]
            if latin:  # the other chart may have both names in Latin, or only one
                artists.append(_first(latin[0]))
                songs.append(latin[1])
            keys = [(normalize(a), normalize(s)) for a in artists for s in songs]
            key = next((k for k in keys if k in scores), keys[0])
            if key in seen:  # two versions of a song
                continue
            seen.add(key)
            scores[key] = scores.get(key, 0) + 1 / (HEAD + rank)
            hit = hits.setdefault(
                key, Hit(title, tuple(dict.fromkeys((first, artist))))
            )
            hits[key] = hit._replace(latin=hit.latin or latin)
    return [hits[key] for key in sorted(scores, key=lambda k: -scores[k])]


async def _with_latin(hits: list[Hit], country: str) -> list[Hit]:
    """Complete the songs that Apple Music does not have in its chart."""
    if not any(hit.latin for hit in hits):  # Deezer has the Thai titles, for example
        return hits
    songs = [
        (h.names[0], h.title)
        for h in hits
        if not (h.latin or is_latin(h.names[0] + h.title))
    ]
    try:
        latin = await itunes.find_latin_names(songs[:MAX_SEARCHED], country)
    except GrooveError as exc:
        logger.warning("Some songs of %s have no Latin title: %s", country, exc)
        return hits
    return [h._replace(latin=h.latin or latin.get((h.names[0], h.title))) for h in hits]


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
    found: dict[str, list[Row]] = {}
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
    hits = _merge(list(found.values()))
    if code != WORLD:
        with time_limit(LATIN_SECONDS):
            hits = await _with_latin(hits, code)
    return Chart(hits, list(found), list(failed))
