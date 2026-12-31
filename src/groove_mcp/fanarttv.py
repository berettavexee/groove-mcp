"""Fanart.tv artwork for MCP — music artists and albums.

Fanart.tv serves community artwork keyed by MusicBrainz IDs: artist thumbs,
backgrounds, logos, clearart and banners, plus album covers and CD art per release
group. A free personal API key is required; with it, new images appear after a
2-day delay. The key is read lazily from FANARTTV_API_KEY, and the tool group stays
hidden until it is set (see REQUIRED_KEYS in registry.py).

Artwork URLs are stable: answers are cached for a week.
API docs: https://fanarttv.docs.apiary.io/
"""

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict

from .config import settings
from .errors import ConfigurationError, NotFoundError
from .http import ApiClient
from .musicbrainz import check_mbid

FANARTTV_API_BASE = "https://webservice.fanart.tv/v3"


def _headers() -> dict[str, str]:
    if not settings.fanarttv_api_key:
        raise ConfigurationError(
            "FANARTTV_API_KEY is not set. Get a free personal key at "
            "https://fanart.tv/get-an-api-key"
        )
    return {"api-key": settings.fanarttv_api_key}


# The quota is not published: requests are spaced to stay reasonable.
_api = ApiClient(
    "fanarttv", "Fanart.tv", FANARTTV_API_BASE, min_interval=0.2, headers=_headers
)

# API field -> model field, for the artist endpoint.
_ART_FIELDS = {
    "artistthumb": "thumbs",
    "artistbackground": "backgrounds",
    "hdmusiclogo": "logos_hd",
    "musiclogo": "logos",
    "hdclearart": "clearart_hd",
    "clearart": "clearart",
    "musicbanner": "banner",
}

# What an album entry can hold.
_ALBUM_KINDS = ("albumcover", "albumthumb", "cdart")


class FanartImage(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str | None = None
    url: str
    lang: str | None = None
    likes: int | None = None  # the API returns them as strings


class FanartArtistArt(BaseModel):
    """Artwork of one artist, by kind."""

    model_config = ConfigDict(populate_by_name=True)

    mbid: str
    name: str | None = None
    thumbs: list[FanartImage] = []
    backgrounds: list[FanartImage] = []
    logos_hd: list[FanartImage] = []
    logos: list[FanartImage] = []
    clearart_hd: list[FanartImage] = []
    clearart: list[FanartImage] = []
    banner: list[FanartImage] = []


class FanartAlbumArt(BaseModel):
    """Artwork of one release group: per release, covers and CD art."""

    model_config = ConfigDict(populate_by_name=True)

    mbid: str
    artist: str | None = None  # the endpoint answers with the artist's name
    # release MBID -> {"albumcover": [...], "cdart": [...]}
    releases: dict[str, dict[str, list[FanartImage]]] = {}


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _trim_image(image: dict) -> dict:
    return {
        "id": image.get("id"),
        "url": image.get("url"),
        "lang": image.get("lang"),
        "likes": _int(image.get("likes")),
    }


def _trim_artist(data: Any) -> dict:
    out: dict[str, Any] = {
        "mbid": (data or {}).get("mbid_id"),
        "name": (data or {}).get("name"),
    }
    for api_field, model_field in _ART_FIELDS.items():
        out[model_field] = [
            _trim_image(i) for i in (data or {}).get(api_field) or [] if i.get("url")
        ]
    return out


def _trim_albums(data: Any, release_group_mbid: str) -> dict:
    # The endpoint answers with the artist's MBID in "mbid_id" and the artwork
    # keyed by release group: the MBID asked for is the reliable one.
    releases: dict[str, dict[str, list]] = {}
    for release_mbid, content in ((data or {}).get("albums") or {}).items():
        entry = {
            kind: [_trim_image(i) for i in content.get(kind) or [] if i.get("url")]
            for kind in _ALBUM_KINDS
            if content.get(kind)
        }
        if entry:
            releases[release_mbid] = entry
    return {
        "mbid": release_group_mbid,
        "artist": (data or {}).get("name"),
        "releases": releases,
    }


async def _get(path: str, transform: Callable[[Any], dict], unknown: str) -> dict:
    def check(data: Any) -> None:
        """Without any artwork, the answer is an empty document, with HTTP 200."""
        if not data:
            raise NotFoundError(unknown)

    return await _api.get(path, check=check, transform=transform, not_found=unknown)


async def get_artist(artist_mbid: str) -> FanartArtistArt:
    """All artwork of an artist by MusicBrainz artist ID."""
    mbid = check_mbid(artist_mbid)
    data = await _get(
        f"/music/{mbid}", _trim_artist, f"No Fanart.tv artwork for artist {mbid}"
    )
    return FanartArtistArt(**data)


async def get_album(release_group_mbid: str) -> FanartAlbumArt:
    """Covers and CD art of a release group (an album, all editions), by its MBID."""
    mbid = check_mbid(release_group_mbid)
    data = await _get(
        f"/music/albums/{mbid}",
        lambda d: _trim_albums(d, mbid),
        f"No Fanart.tv artwork for release group {mbid}",
    )
    return FanartAlbumArt(**data)
