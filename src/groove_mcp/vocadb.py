"""VocaDB for MCP — Vocaloid/UTAU song database, no key.

VocaDB (vocadb.net) is the community database of Vocaloid and related songs:
songs with their artists, albums, PVs (YouTube/NicoNico), ratings and tags.
Its public API needs no key; be polite and answers are cached for a day.
API docs: https://github.com/VocaDB/vocadb/wiki/Public-API
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .http import ApiClient

VOCADB_BASE = "https://vocadb.net/api"

_api = ApiClient("vocadb", "VocaDB", VOCADB_BASE, min_interval=0.5)

MAX_RESULTS = 50


class VocaDBSong(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: int
    name: str | None = None
    artist_string: str | None = Field(None, alias="artistString")
    song_type: str | None = Field(None, alias="songType")
    length_seconds: int | None = Field(None, alias="lengthSeconds")
    publish_date: str | None = Field(None, alias="publishDate")
    rating_score: float | None = Field(None, alias="ratingScore")
    favorited_times: int | None = Field(None, alias="favoritedTimes")
    pvs: list[dict] = []  # {"service": "Youtube", "url": ...}
    picture: str | None = Field(None, alias="thumbUrl")
    url: str | None = None


class VocaDBArtist(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: int
    name: str | None = None
    artist_type: str | None = Field(None, alias="artistType")
    picture: str | None = Field(None, alias="thumbUrl")
    url: str | None = None


_SONG_FIELDS = (
    "id",
    "name",
    "artistString",
    "songType",
    "lengthSeconds",
    "publishDate",
    "ratingScore",
    "favoritedTimes",
)
_ARTIST_FIELDS = ("id", "name", "artistType")


def _trim(item: dict, fields: tuple[str, ...], page: str) -> dict:
    trimmed = {k: item[k] for k in fields if k in item}
    trimmed["thumbUrl"] = (item.get("mainPicture") or {}).get("urlThumb")
    trimmed["url"] = f"https://vocadb.net/{page}/{item['id']}"
    return trimmed


def _trim_songs(data: Any) -> list[dict]:
    songs = []
    for item in (data or {}).get("items") or []:
        song = _trim(item, _SONG_FIELDS, "S")
        song["pvs"] = [
            {"service": pv.get("service"), "url": pv.get("url")}
            for pv in item.get("pvs") or []
            if pv.get("url")
        ]
        songs.append(song)
    return songs


def _trim_artists(data: Any) -> list[dict]:
    return [
        _trim(item, _ARTIST_FIELDS, "Ar") for item in (data or {}).get("items") or []
    ]


async def search_songs(query: str, limit: int = 10) -> list[VocaDBSong]:
    """Search VocaDB songs by title, even partial; the best rated first."""
    data = await _api.get(
        "/songs",
        {
            "query": query,
            # The default is the exact title. Sorted by name, which is the other
            # default, covers and remixes would then hide the original song.
            "nameMatchMode": "Auto",
            "sort": "RatingScore",
            "maxResults": max(1, min(limit, MAX_RESULTS)),
            "fields": "MainPicture,PVs",
        },
        transform=_trim_songs,
    )
    return [VocaDBSong(**i) for i in data]


async def search_artists(query: str, limit: int = 10) -> list[VocaDBArtist]:
    """Search VocaDB artists (producers, singers...) by name; most followed first."""
    data = await _api.get(
        "/artists",
        {
            "query": query,
            "nameMatchMode": "Auto",
            "sort": "FollowerCount",
            "maxResults": max(1, min(limit, MAX_RESULTS)),
            "fields": "MainPicture",
        },
        transform=_trim_artists,
    )
    return [VocaDBArtist(**i) for i in data]
