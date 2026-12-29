"""Genius metadata tools for MCP.

Genius is a crowd-sourced database of song lyrics and musical knowledge.
Every endpoint requires a (free) access token.

API docs: https://docs.genius.com/
"""

from collections.abc import Iterable
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from .cache import cached_items, fetch_each, year_ttl
from .config import settings
from .errors import ConfigurationError, GrooveError, NotFoundError
from .http import ApiClient
from .matching import Song, first_year, main_title, name_similarity

GENIUS_API_BASE = "https://api.genius.com"
MAX_RELATED_SONGS = 10


def _headers() -> dict[str, str]:
    if not settings.genius_access_token:
        raise ConfigurationError(
            "GENIUS_ACCESS_TOKEN is not set. Get a free token at "
            "https://genius.com/api-clients"
        )
    return {"Authorization": f"Bearer {settings.genius_access_token}"}


# The quota is not published: requests are spaced to stay reasonable.
_api = ApiClient(
    "genius", "Genius", GENIUS_API_BASE, min_interval=0.1, headers=_headers
)


def _plain(value: Any) -> Any:
    """Formatted texts come as {"plain": "..."}, depending on `text_format`."""
    value = value.get("plain") if isinstance(value, dict) else value
    return None if value == "?" else value  # stands for a missing text


def _text(value: str) -> str:
    """Genius glues some words with non-breaking spaces."""
    return value.replace("\xa0", " ")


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

    # From song endpoint
    featured_artists: list[str] | None = None
    producers: list[str] | None = None
    writers: list[str] | None = None
    credits: dict[str, list[str]] | None = None  # names by role
    recording_location: str | None = None
    # By type (samples, sampled_in, covered_by...): total count and first songs
    relationships: dict[str, dict] | None = None

    _plain_description = field_validator("description", mode="before")(_plain)
    _spaces = field_validator("full_title", "artist_names")(
        lambda value: value and _text(value)
    )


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


def _names(artists: list[dict] | None) -> list[str] | None:
    return [_text(a["name"]) for a in artists or []] or None


def _song(data: dict) -> GeniusSong:
    """Parse a song; only its own endpoint has credits and related songs."""
    relationships = {
        relation["relationship_type"]: {
            "count": len(relation["songs"]),
            "songs": [
                {"id": song["id"], "title": _text(song["full_title"])}
                for song in relation["songs"][:MAX_RELATED_SONGS]
            ],
        }
        for relation in data.get("song_relationships") or []
        if relation["songs"]
    }
    credits = {
        performance["label"]: _names(performance["artists"]) or []
        for performance in data.get("custom_performances") or []
    }
    return GeniusSong(
        **{
            **data,
            "featured_artists": _names(data.get("featured_artists")),
            "producers": _names(data.get("producer_artists")),
            "writers": _names(data.get("writer_artists")),
            "credits": credits or None,
            "relationships": relationships or None,
        }
    )


async def _get(path: str, params: dict | None = None, *, cache: bool = True) -> dict:
    # Checked first, so that a missing token is reported even on a cache hit.
    _headers()
    return (await _api.get(path, params, check=_check, cache=cache))["response"]


async def search_songs(query: str, limit: int = 10) -> list[GeniusSong]:
    """Search Genius for songs (max 20)."""
    limit = max(1, min(limit, 20))
    data = await _get("/search", {"q": query, "per_page": limit})
    return [_song(h["result"]) for h in data["hits"][:limit]]


async def _fetch_release_year(song: Song) -> int | None:
    artist, title = song
    # Only the year is worth keeping.
    data = await _get("/search", {"q": f"{artist} {main_title(title)}"}, cache=False)
    results = [hit["result"] for hit in data["hits"]]
    return first_year(
        song,
        (
            (
                r["title"],
                r["primary_artist"]["name"],
                (r.get("release_date_components") or {}).get("year"),
            )
            for r in results
        ),
        closest=True,  # a live version has its own page and its own date
    )


async def get_release_years(songs: Iterable[Song]) -> dict[Song, int | None]:
    """Year of the first release of songs, given by artist and title.

    There is a request for each new song. Songs are missing from the result when
    Genius refuses to answer, and all of them are without a token.
    """
    if not settings.genius_access_token:
        return {}
    years, _ = await cached_items(
        "genius",
        "/release-year",
        songs,
        lambda new: fetch_each(new, _fetch_release_year),
        ttl=year_ttl,
    )
    return years


async def get_song(song_id: int) -> GeniusSong:
    """Get a song by Genius ID, with credits, samples, covers and remixes."""
    data = await _get(f"/songs/{song_id}", {"text_format": "plain"})
    return _song(data["song"])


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


async def find_artist(names: list[str], title: str = "") -> GeniusArtist:
    """Find an artist by any of its names, through its songs.

    Genius has no artist search, and writes some names twice, such as
    "愛探眼影 (Aisagasu Eye Shadow)". The title of a song tells homonyms apart.
    """
    for song in await search_songs(f"{names[0]} {title}".strip()):
        if not (artist := song.primary_artist):
            continue
        if title and name_similarity(title, song.title) < 0.8:  # "紅蓮華 (Gurenge)"
            continue
        if max(name_similarity(name, artist.name) for name in names) >= 0.9:
            return await get_artist(artist.id)
    raise NotFoundError(f"No Genius artist named {names[0]!r}")


async def get_artist_songs(
    artist_id: int, limit: int = 20, sort: str = "popularity"
) -> list[GeniusSong]:
    """Get songs by an artist (max 50), sorted by "popularity" or "title"."""
    limit = max(1, min(limit, 50))
    data = await _get(f"/artists/{artist_id}/songs", {"per_page": limit, "sort": sort})
    return [_song(s) for s in data["songs"][:limit]]
