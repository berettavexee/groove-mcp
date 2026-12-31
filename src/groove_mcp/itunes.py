"""iTunes Search API tools for MCP.

Apple's iTunes Search API — no authentication required.
API docs: https://performance-partners.apple.com/search-api
"""

import time
from collections import deque
from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from .cache import cached_items, fetch_each, rest_of_day, year_ttl
from .http import ApiClient
from .matching import (
    SAME_SONG,
    Song,
    first_year,
    is_latin,
    main_title,
    name_similarity,
    similarity,
)

ITUNES_SEARCH_BASE = "https://itunes.apple.com"
MAX_RESULTS = 200
YEARS_PER_MINUTE = 20  # what Apple allows, approximately

_api = ApiClient("itunes", "iTunes", ITUNES_SEARCH_BASE)


class ITunesBase(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ITunesTrack(ITunesBase):
    track_id: int
    track_name: str
    artist_name: str
    artist_id: int | None = None
    collection_name: str | None = None  # Album name
    collection_id: int | None = None
    track_number: int | None = None
    disc_number: int | None = None
    track_time_millis: int | None = None
    country: str | None = None
    currency: str | None = None
    primary_genre_name: str | None = None
    release_date: str | None = None
    preview_url: str | None = None
    artwork_url_100: str | None = None
    track_view_url: str | None = None
    is_streamable: bool | None = None


class ITunesAlbum(ITunesBase):
    collection_id: int
    collection_name: str
    artist_name: str
    artist_id: int | None = None
    track_count: int | None = None
    copyright: str | None = None
    country: str | None = None
    currency: str | None = None
    primary_genre_name: str | None = None
    release_date: str | None = None
    artwork_url_100: str | None = None
    collection_view_url: str | None = None


class ITunesArtist(ITunesBase):
    artist_id: int
    artist_name: str
    artist_link_url: str | None = None
    primary_genre_name: str | None = None
    primary_genre_id: int | None = None


def _clamp(limit: int) -> int:
    return max(1, min(limit, MAX_RESULTS))


async def _search(term: str, entity: str, limit: int, country: str) -> list[dict]:
    params = {
        "term": term,
        "entity": entity,
        "limit": _clamp(limit),
        "country": country,
    }
    return (await _api.get("/search", params))["results"]


_year_requests: deque[float] = deque(maxlen=YEARS_PER_MINUTE)


async def _fetch_release_year(song: Song) -> int | None:
    artist, title = song
    params = {
        "term": f"{artist} {main_title(title)}",
        "entity": "song",
        "limit": 25,
        "country": "US",
    }
    # Only the year is worth keeping.
    results = (await _api.get("/search", params, cache=False))["results"]
    return first_year(
        song,
        (
            (r.get("trackName", ""), r.get("artistName"), int(r["releaseDate"][:4]))
            for r in results
            if r.get("releaseDate")
        ),
    )


async def _fetch_release_years(songs: list[Song]) -> dict[Song, int | None]:
    now = time.monotonic()
    recent = sum(now - moment < 60 for moment in _year_requests)
    songs = songs[: YEARS_PER_MINUTE - recent]
    _year_requests.extend([now] * len(songs))
    return await fetch_each(songs, _fetch_release_year)


async def get_release_years(songs: Iterable[Song]) -> dict[Song, int | None]:
    """Year of the first release of songs, given by artist and title.

    There is a request for each new song, and few are allowed: put the most useful
    ones first. The others are missing from the result.
    """
    years, _ = await cached_items(
        "itunes",
        "/release-year",
        songs,
        _fetch_release_years,
        ttl=year_ttl,
    )
    return years


async def get_latin_names(track_ids: Iterable[str]) -> dict[str, Song]:
    """Artist and title of tracks as they are written abroad, with a single request.

    For example "Mrs. GREEN APPLE" and "Lilac" for "ライラック", in Japan.
    """
    params = {
        "id": ",".join(track_ids),
        "country": "GB",  # has more of them than the other stores
        "lang": "en_us",
    }
    found = (await _api.get("/lookup", params, ttl=rest_of_day))["results"]
    return {
        str(t["trackId"]): (t["artistName"], t["trackName"])
        for t in found
        if t.get("trackId") and is_latin(t.get("trackName", ""))
    }


async def find_latin_names(songs: Iterable[Song], country: str) -> dict[Song, Song]:
    """The same for songs without an ID, with a request for each: few are allowed.

    The artist found abroad must be the one asked for, and is then the proof that the
    song is the right one.
    """

    async def find(song: Song) -> list[str]:
        artist, title = song
        term = f"{artist} {main_title(title)}"
        found = await _search(term, "song", 10, country.upper())
        same = (t for t in found if similarity(title, t.get("trackName")) == 1)
        return [str(t["trackId"]) for t in same]

    track_ids = await fetch_each(songs, find)
    if not any(track_ids.values()):
        return {}
    names = await get_latin_names(i for ids in track_ids.values() for i in ids)
    latin: dict[Song, Song] = {}
    for song, ids in track_ids.items():
        for artist, title in (names[i] for i in ids if i in names):
            if name_similarity(song[0], artist) >= SAME_SONG:
                # Only a live version may be sold abroad, though not asked for.
                usual = main_title(song[1]) == song[1]
                latin[song] = artist, main_title(title) if usual else title
                break
    return latin


async def _lookup(id_: int, entity: str, limit: int, country: str) -> list[dict]:
    params = {
        "id": id_,
        "entity": entity,
        "limit": _clamp(limit),  # defaults to 50 when omitted
        "country": country,
    }
    return (await _api.get("/lookup", params))["results"]


async def search_tracks(
    query: str, limit: int = 25, country: str = "US"
) -> list[ITunesTrack]:
    """Search iTunes for tracks."""
    return [ITunesTrack(**r) for r in await _search(query, "song", limit, country)]


async def search_albums(
    query: str, limit: int = 25, country: str = "US"
) -> list[ITunesAlbum]:
    """Search iTunes for albums."""
    return [ITunesAlbum(**r) for r in await _search(query, "album", limit, country)]


async def search_artists(
    query: str, limit: int = 25, country: str = "US"
) -> list[ITunesArtist]:
    """Search iTunes for artists."""
    results = await _search(query, "musicArtist", limit, country)
    return [ITunesArtist(**r) for r in results]


async def get_album_tracks(album_id: int, country: str = "US") -> list[ITunesTrack]:
    """Get all tracks from an album."""
    results = await _lookup(album_id, "song", MAX_RESULTS, country)
    return [ITunesTrack(**r) for r in results if "trackName" in r]


async def get_artist_albums(
    artist_id: int, limit: int = 25, country: str = "US"
) -> list[ITunesAlbum]:
    """Get albums from an artist (up to 200)."""
    results = await _lookup(artist_id, "album", limit, country)
    return [ITunesAlbum(**r) for r in results if "collectionType" in r]
