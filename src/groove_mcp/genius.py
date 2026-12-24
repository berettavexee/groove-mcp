"""Genius metadata tools for MCP.

Genius is a crowd-sourced database of song lyrics and musical knowledge.
Every endpoint requires a (free) access token.

API docs: https://docs.genius.com/
"""

from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from .config import settings
from .errors import ConfigurationError, GrooveError
from .http import ApiClient

GENIUS_API_BASE = "https://api.genius.com"


def _headers() -> dict[str, str]:
    if not settings.genius_access_token:
        raise ConfigurationError(
            "GENIUS_ACCESS_TOKEN is not set. Get a free token at "
            "https://genius.com/api-clients"
        )
    return {"Authorization": f"Bearer {settings.genius_access_token}"}


_api = ApiClient("genius", "Genius", GENIUS_API_BASE, headers=_headers)


def _plain(value: Any) -> Any:
    """Formatted texts come as {"plain": "..."}, depending on `text_format`."""
    return value.get("plain") if isinstance(value, dict) else value


class GeniusBase(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class GeniusRef(GeniusBase):
    """Short reference to an artist or an album."""

    id: int
    name: str
    url: str | None = None


class GeniusSong(GeniusBase):
    id: int
    title: str
    full_title: str | None = None
    url: str | None = None
    song_art_image_url: str | None = None

    artist_names: str | None = None
    primary_artist: GeniusRef | None = None

    album: GeniusRef | None = None
    release_date: str | None = None
    release_date_for_display: str | None = None
    description: str | None = None

    lyrics_state: str | None = None  # complete, incomplete
    annotation_count: int | None = None
    pyongs_count: int | None = None  # Genius upvotes

    _plain_description = field_validator("description", mode="before")(_plain)


class GeniusArtist(GeniusBase):
    id: int
    name: str
    url: str | None = None
    image_url: str | None = None
    followers_count: int | None = None
    is_verified: bool = False

    # From artist endpoint
    description: str | None = None
    instagram: str | None = Field(
        None, validation_alias=AliasChoices("instagram_name", "instagram")
    )
    twitter: str | None = Field(
        None, validation_alias=AliasChoices("twitter_name", "twitter")
    )

    _plain_description = field_validator("description", mode="before")(_plain)


class GeniusAnnotation(GeniusBase):
    id: int
    fragment: str | None = None  # annotated lyrics
    body: str | None = None
    votes_total: int | None = None
    verified: bool = False

    _plain_body = field_validator("body", mode="before")(_plain)


def _check(data: Any) -> None:
    meta = (data or {}).get("meta", {})
    if meta.get("status") not in (200, None):
        raise GrooveError(f"Genius API error: {meta.get('message', 'Unknown')}")


async def _get(path: str, params: dict | None = None) -> dict:
    # Checked first, so that a missing token is reported even on a cache hit.
    _headers()
    return (await _api.get(path, params, check=_check))["response"]


async def search_songs(query: str, limit: int = 10) -> list[GeniusSong]:
    """Search Genius for songs (max 20)."""
    limit = max(1, min(limit, 20))
    data = await _get("/search", {"q": query, "per_page": limit})
    return [GeniusSong(**h["result"]) for h in data["hits"][:limit]]


async def get_song(song_id: int) -> GeniusSong:
    """Get a song by Genius ID."""
    data = await _get(f"/songs/{song_id}", {"text_format": "plain"})
    return GeniusSong(**data["song"])


async def get_song_annotations(song_id: int, limit: int = 20) -> list[GeniusAnnotation]:
    """Get annotations (explanations) for a song, with the annotated lyrics."""
    data = await _get(
        "/referents",
        {
            "song_id": song_id,
            "text_format": "plain",
            "per_page": max(1, min(limit, 50)),
        },
    )
    return [
        GeniusAnnotation(**{**annotation, "fragment": referent.get("fragment")})
        for referent in data["referents"]
        for annotation in referent.get("annotations", [])
    ]


async def get_artist(artist_id: int) -> GeniusArtist:
    """Get an artist by Genius ID."""
    data = await _get(f"/artists/{artist_id}", {"text_format": "plain"})
    return GeniusArtist(**data["artist"])


async def get_artist_songs(
    artist_id: int, limit: int = 20, sort: str = "popularity"
) -> list[GeniusSong]:
    """Get songs by an artist (max 50), sorted by "popularity" or "title"."""
    limit = max(1, min(limit, 50))
    data = await _get(f"/artists/{artist_id}/songs", {"per_page": limit, "sort": sort})
    return [GeniusSong(**s) for s in data["songs"][:limit]]
