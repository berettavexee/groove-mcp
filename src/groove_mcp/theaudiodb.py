"""TheAudioDB metadata tools for MCP.

TheAudioDB is a community-driven music database providing artwork,
artist bios, album info, and music videos. Free API key required.

API docs: https://www.theaudiodb.com/api_guide.html
Get a free API key at: https://www.theaudiodb.com/
"""

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .cache import cached_get
from .config import settings

AUDIODB_API_BASE = "https://www.theaudiodb.com/api/v1/json"


class AudioDBBase(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class AudioDBArtist(AudioDBBase):
    id_artist: str | None = Field(None, alias="idArtist")
    str_artist: str | None = Field(None, alias="strArtist")
    str_artist_alternate: str | None = Field(None, alias="strArtistAlternate")
    str_biography_en: str | None = Field(None, alias="strBiographyEN")
    str_biography_fr: str | None = Field(None, alias="strBiographyFR")
    str_genre: str | None = Field(None, alias="strGenre")
    str_style: str | None = Field(None, alias="strStyle")
    str_country: str | None = Field(None, alias="strCountry")
    str_website: str | None = Field(None, alias="strWebsite")
    str_facebook: str | None = Field(None, alias="strFacebook")
    str_twitter: str | None = Field(None, alias="strTwitter")
    int_formed_year: str | None = Field(None, alias="intFormedYear")
    int_members: str | None = Field(None, alias="intMembers")
    str_disambiguation: str | None = Field(None, alias="strDisambiguation")

    str_artist_thumb: str | None = Field(None, alias="strArtistThumb")
    str_artist_logo: str | None = Field(None, alias="strArtistLogo")
    str_artist_fanart: str | None = Field(None, alias="strArtistFanart")
    str_artist_banner: str | None = Field(None, alias="strArtistBanner")


class AudioDBAlbum(AudioDBBase):
    id_album: str | None = Field(None, alias="idAlbum")
    str_album: str | None = Field(None, alias="strAlbum")
    str_artist: str | None = Field(None, alias="strArtist")
    id_artist: str | None = Field(None, alias="idArtist")
    int_year_released: str | None = Field(None, alias="intYearReleased")
    str_genre: str | None = Field(None, alias="strGenre")
    str_style: str | None = Field(None, alias="strStyle")
    str_label: str | None = Field(None, alias="strLabel")
    str_release_format: str | None = Field(None, alias="strReleaseFormat")
    str_description_en: str | None = Field(None, alias="strDescriptionEN")
    int_sales: str | None = Field(None, alias="intSales")
    int_loved: str | None = Field(None, alias="intLoved")

    str_album_thumb: str | None = Field(None, alias="strAlbumThumb")
    str_album_cd_art: str | None = Field(None, alias="strAlbumCDArt")
    str_album_3d_case: str | None = Field(None, alias="strAlbum3DCase")
    str_album_banner: str | None = Field(None, alias="strAlbumBanner")


class AudioDBTrack(AudioDBBase):
    id_track: str | None = Field(None, alias="idTrack")
    str_track: str | None = Field(None, alias="strTrack")
    str_album: str | None = Field(None, alias="strAlbum")
    str_artist: str | None = Field(None, alias="strArtist")
    id_album: str | None = Field(None, alias="idAlbum")
    id_artist: str | None = Field(None, alias="idArtist")
    int_track_number: str | None = Field(None, alias="intTrackNumber")
    int_duration: str | None = Field(None, alias="intDuration")
    str_genre: str | None = Field(None, alias="strGenre")
    str_description_en: str | None = Field(None, alias="strDescriptionEN")
    str_track_thumb: str | None = Field(None, alias="strTrackThumb")
    str_music_vid: str | None = Field(None, alias="strMusicVid")


def _api_key() -> str:
    """Get the TheAudioDB API key."""
    key = settings.theaudiodb_api_key or "123"  # "123" is the public test key
    return key


async def _get(endpoint: str) -> dict:
    """Make a GET request to TheAudioDB API (with caching)."""
    key = _api_key()
    full_endpoint = f"{key}/{endpoint}"

    async def _fetch() -> dict:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{AUDIODB_API_BASE}/{full_endpoint}")
            resp.raise_for_status()
            return resp.json()

    if not settings.cache_enabled:
        return await _fetch()

    return await cached_get("theaudiodb", endpoint, None, _fetch)


async def search_artists(query: str) -> list[AudioDBArtist]:
    """Search TheAudioDB for artists.

    Args:
        query: Artist name to search.
    """
    data = await _get(f"search.php?s={query}")
    artists = data.get("artists") or []
    return [AudioDBArtist(**a) for a in artists]


async def get_artist(artist_id: str) -> AudioDBArtist | None:
    """Get an artist by TheAudioDB ID.

    Args:
        artist_id: TheAudioDB artist ID.
    """
    data = await _get(f"artist.php?i={artist_id}")
    artists = data.get("artists") or []
    if artists:
        return AudioDBArtist(**artists[0])
    return None


async def get_artist_albums(artist_id: str) -> list[AudioDBAlbum]:
    """Get all albums by an artist.

    Args:
        artist_id: TheAudioDB artist ID.
    """
    data = await _get(f"album.php?i={artist_id}")
    albums = data.get("album") or []
    return [AudioDBAlbum(**a) for a in albums]


async def search_albums(query: str, artist: str | None = None) -> list[AudioDBAlbum]:
    """Search TheAudioDB for albums.

    Args:
        query: Album name to search.
        artist: Optional artist name filter.
    """
    endpoint = f"searchalbum.php?s={artist or ''}&a={query}"
    data = await _get(endpoint)
    albums = data.get("album") or []
    return [AudioDBAlbum(**a) for a in albums]


async def get_album(album_id: str) -> AudioDBAlbum | None:
    """Get an album by TheAudioDB ID.

    Args:
        album_id: TheAudioDB album ID.
    """
    data = await _get(f"album-mb.php?i={album_id}")
    albums = data.get("album") or []
    if albums:
        return AudioDBAlbum(**albums[0])
    return None


async def get_album_tracks(album_id: str) -> list[AudioDBTrack]:
    """Get all tracks from an album.

    Args:
        album_id: TheAudioDB album ID.
    """
    data = await _get(f"track.php?m={album_id}")
    tracks = data.get("track") or []
    return [AudioDBTrack(**t) for t in tracks]


async def search_tracks(query: str, artist: str | None = None) -> list[AudioDBTrack]:
    """Search TheAudioDB for tracks.

    Args:
        query: Track name to search.
        artist: Optional artist name filter.
    """
    endpoint = f"searchtrack.php?s={artist or ''}&t={query}"
    data = await _get(endpoint)
    tracks = data.get("track") or []
    return [AudioDBTrack(**t) for t in tracks]


async def get_artist_videos(artist_id: str) -> list[dict]:
    """Get music videos for an artist.

    Args:
        artist_id: TheAudioDB artist ID.
    """
    data = await _get(f"mvid.php?i={artist_id}")
    return data.get("mvids") or []
