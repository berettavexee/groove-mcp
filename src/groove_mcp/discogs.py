"""Discogs for MCP — physical media: pressings, credits, barcode lookup.

Discogs is the community database of vinyl, CDs and cassettes. A release is a single
pressing, with its labels, catalog numbers, tracklist, credits and images; a master
gathers all the pressings of an album. Each kind of entry has its own IDs: the same
number is another record elsewhere.

A free personal access token is required, read lazily from DISCOGS_TOKEN; the tool group
stays hidden until it is set (see REQUIRED_KEYS in registry.py). Authenticated requests
are limited to 60 per minute, so one every 1.05 s is enforced here.

API docs: https://www.discogs.com/developers/
"""

import re
from typing import Any

from pydantic import BaseModel

from .config import settings
from .errors import ConfigurationError
from .http import ApiClient

DISCOGS_API_BASE = "https://api.discogs.com"

MAX_RESULTS = 100
# Images besides the front cover. Their URLs are long, and some entries have dozens.
MAX_IMAGES = 5


def _headers() -> dict[str, str]:
    if not settings.discogs_token:
        raise ConfigurationError(
            "DISCOGS_TOKEN is not set. Get a personal access token at "
            "https://www.discogs.com/settings/developers"
        )
    return {"Authorization": f"Discogs token={settings.discogs_token}"}


_api = ApiClient(
    "discogs", "Discogs", DISCOGS_API_BASE, min_interval=1.05, headers=_headers
)

_SEARCH_TYPES = frozenset({"release", "master", "artist", "label"})


class DiscogsSearchResult(BaseModel):
    id: int  # of an entry of this type
    type: str | None = None
    title: str | None = None
    year: str | None = None
    country: str | None = None
    label: str | None = None  # the first one, which the catalog number belongs to
    catno: str | None = None
    formats: list[str] = []
    genres: list[str] = []
    styles: list[str] = []
    master_id: int | None = None
    thumb: str | None = None
    cover_image: str | None = None


class DiscogsLabel(BaseModel):
    name: str
    catno: str | None = None


class DiscogsTrack(BaseModel):
    position: str | None = None
    title: str
    duration: str | None = None
    type: str | None = None  # "heading", or "index" for a work in several parts
    artists: list[str] = []  # when they are not those of the album
    credits: dict[str, list[str]] = {}  # role -> names
    sub_tracks: list["DiscogsTrack"] = []  # parts of an "index"


class DiscogsRelease(BaseModel):
    """One pressing of an album."""

    id: int
    title: str | None = None
    artists: list[str] = []
    year: int | None = None
    released: str | None = None
    labels: list[DiscogsLabel] = []
    country: str | None = None
    formats: list[str] = []
    genres: list[str] = []
    styles: list[str] = []
    tracklist: list[DiscogsTrack] = []
    credits: dict[str, list[str]] = {}  # role -> names, those of the tracks aside
    front_image: str | None = None
    images: list[str] = []  # the other ones
    barcode: list[str] = []
    master_id: int | None = None
    notes: str | None = None


class DiscogsMaster(BaseModel):
    """An album, whatever its pressing."""

    id: int
    title: str | None = None
    artists: list[str] = []
    year: int | None = None  # of the first pressing
    genres: list[str] = []
    styles: list[str] = []
    tracklist: list[DiscogsTrack] = []
    front_image: str | None = None
    main_release: int | None = None  # ID of the reference pressing
    notes: str | None = None


class DiscogsArtist(BaseModel):
    id: int
    name: str | None = None
    real_name: str | None = None
    profile: str | None = None
    images: list[str] = []
    members: list[str] = []
    aliases: list[str] = []
    urls: list[str] = []


def _compact_barcode(barcode: str) -> str:
    """The same barcode is written with or without spaces."""
    return re.sub(r"[\s-]", "", barcode)


def _names(people: list[dict] | None) -> list[str]:
    return [p["name"] for p in people or [] if p.get("name")]


def _credits(people: list[dict] | None) -> dict[str, list[str]]:
    """Names by role, with the tracks that a credit is limited to."""
    credits: dict[str, list[str]] = {}
    for person in people or []:
        if name := person.get("name"):
            tracks = person.get("tracks")
            credits.setdefault(person.get("role") or "Credit", []).append(
                f"{name} ({tracks})" if tracks else name
            )
    return credits


def _images(data: dict, kind: str) -> list[str]:
    """URLs of the "primary" image, which is the front cover, or of the other ones."""
    images = data.get("images") or []
    return [i["uri"] for i in images if i.get("type") == kind and i.get("uri")]


def _trim_tracks(tracks: list[dict] | None) -> list[dict]:
    return [
        {
            "position": track.get("position"),
            "title": track["title"],
            "duration": track.get("duration"),
            "type": None if track.get("type_") == "track" else track.get("type_"),
            "artists": _names(track.get("artists")),
            "credits": _credits(track.get("extraartists")),
            "sub_tracks": _trim_tracks(track.get("sub_tracks")),
        }
        for track in tracks or []
        if track.get("title")
    ]


def _trim_album(data: dict) -> dict:
    """What a release and a master have in common."""
    return {
        "id": data.get("id"),
        "title": data.get("title"),
        "artists": _names(data.get("artists")),
        "year": data.get("year") or None,  # 0 when it is unknown
        "genres": data.get("genres") or [],
        "styles": data.get("styles") or [],
        "tracklist": _trim_tracks(data.get("tracklist")),
        "front_image": next(iter(_images(data, "primary")), None),
        "notes": data.get("notes"),
    }


def _trim_release(data: dict) -> dict:
    return {
        **_trim_album(data),
        "released": data.get("released"),
        "labels": [
            {"name": label["name"], "catno": label.get("catno")}
            for label in data.get("labels") or []
        ],
        "country": data.get("country"),
        "formats": [
            ", ".join([f["name"], *(f.get("descriptions") or [])])
            for f in data.get("formats") or []
        ],
        "credits": _credits(data.get("extraartists")),
        "images": _images(data, "secondary")[:MAX_IMAGES],
        "barcode": list(
            dict.fromkeys(
                _compact_barcode(i["value"])
                for i in data.get("identifiers") or []
                if i.get("type") == "Barcode" and i.get("value")
            )
        ),
        "master_id": data.get("master_id"),
    }


def _trim_master(data: dict) -> dict:
    return {**_trim_album(data), "main_release": data.get("main_release")}


def _trim_artist(data: dict) -> dict:
    images = _images(data, "primary") + _images(data, "secondary")
    return {
        "id": data.get("id"),
        "name": data.get("name"),
        "real_name": data.get("realname"),
        "profile": data.get("profile"),
        "images": images[:MAX_IMAGES],
        "members": _names(data.get("members")),
        "aliases": _names(data.get("aliases")),
        "urls": [url for url in data.get("urls") or [] if url],
    }


def _trim_search(data: dict) -> dict:
    return {
        "total": data["pagination"]["items"],
        "results": [
            {
                "id": r.get("id"),
                "type": r.get("type"),
                "title": r.get("title"),
                "year": r.get("year"),
                "country": r.get("country"),
                # Publishers and pressing plants follow, without anything to tell them
                # from other labels.
                "label": next(iter(r.get("label") or []), None),
                "catno": r.get("catno"),
                "formats": r.get("format") or [],
                "genres": r.get("genre") or [],
                "styles": r.get("style") or [],
                "master_id": r.get("master_id") or None,
                "thumb": r.get("thumb"),
                "cover_image": r.get("cover_image"),
            }
            for r in data["results"]
        ],
    }


async def search(
    query: str | None = None,
    barcode: str | None = None,
    type: str = "release",
    limit: int = 25,
) -> dict:
    """Search the Discogs database by text, by barcode (UPC/EAN), or both."""
    query = (query or "").strip()
    barcode = _compact_barcode(barcode or "")
    if not query and not barcode:
        raise ValueError("Provide query or barcode")
    type = type.strip().lower()
    if type not in _SEARCH_TYPES:
        raise ValueError(f"type must be one of: {', '.join(sorted(_SEARCH_TYPES))}")
    params: dict[str, Any] = {
        "type": type,
        "per_page": max(1, min(limit, MAX_RESULTS)),
    }
    if query:
        params["q"] = query
    if barcode:
        params["barcode"] = barcode
    data = await _api.get("/database/search", params, transform=_trim_search)
    return {
        "total": data["total"],
        "results": [DiscogsSearchResult(**r) for r in data["results"]],
    }


async def get_release(release_id: int) -> DiscogsRelease:
    """One pressing of an album: labels, tracklist, credits, images, barcode."""
    data = await _api.get(
        f"/releases/{release_id}",
        transform=_trim_release,
        not_found=f"No Discogs release {release_id}",
    )
    return DiscogsRelease(**data)


async def get_master(master_id: int) -> DiscogsMaster:
    """An album whatever its pressing: original year, tracklist, main release."""
    data = await _api.get(
        f"/masters/{master_id}",
        transform=_trim_master,
        not_found=f"No Discogs master {master_id}",
    )
    return DiscogsMaster(**data)


async def get_artist(artist_id: int) -> DiscogsArtist:
    """A Discogs artist: profile, images, members, aliases, external URLs."""
    data = await _api.get(
        f"/artists/{artist_id}",
        transform=_trim_artist,
        not_found=f"No Discogs artist {artist_id}",
    )
    return DiscogsArtist(**data)
