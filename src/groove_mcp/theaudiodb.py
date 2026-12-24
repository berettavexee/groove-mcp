"""TheAudioDB metadata tools for MCP.

TheAudioDB is a community-driven music database providing artwork,
artist bios, album info, music videos and some audio features.

API docs: https://www.theaudiodb.com/free_music_api
"""

from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from .config import settings
from .http import ApiClient

AUDIODB_API_BASE = "https://www.theaudiodb.com/api/v1/json"
PUBLIC_TEST_KEY = "123"

_api = ApiClient("theaudiodb", "TheAudioDB", AUDIODB_API_BASE, min_interval=0.3)


class AudioDBBase(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


def _localized(prefix: str, lang: str) -> Any:
    """Localized text; English has lost its suffix in the current API."""
    name = f"str_{prefix.lower()}_{lang.lower()}"
    aliases = [name, f"str{prefix}{lang}"]
    if lang == "EN":
        aliases.append(f"str{prefix}")
    return Field(None, validation_alias=AliasChoices(*aliases))


class AudioDBArtist(AudioDBBase):
    id_artist: str | None = Field(None, alias="idArtist")
    str_artist: str | None = Field(None, alias="strArtist")
    str_artist_alternate: str | None = Field(None, alias="strArtistAlternate")
    str_musicbrainz_id: str | None = Field(None, alias="strMusicBrainzID")
    str_biography_en: str | None = _localized("Biography", "EN")
    str_biography_fr: str | None = _localized("Biography", "FR")
    str_genre: str | None = Field(None, alias="strGenre")
    str_style: str | None = Field(None, alias="strStyle")
    str_mood: str | None = Field(None, alias="strMood")
    str_country: str | None = Field(None, alias="strCountry")
    str_label: str | None = Field(None, alias="strLabel")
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
    str_musicbrainz_id: str | None = Field(None, alias="strMusicBrainzID")
    int_year_released: str | None = Field(None, alias="intYearReleased")
    str_genre: str | None = Field(None, alias="strGenre")
    str_style: str | None = Field(None, alias="strStyle")
    str_mood: str | None = Field(None, alias="strMood")
    str_label: str | None = Field(None, alias="strLabel")
    str_release_format: str | None = Field(None, alias="strReleaseFormat")
    str_description_en: str | None = _localized("Description", "EN")
    str_description_fr: str | None = _localized("Description", "FR")
    str_review: str | None = Field(None, alias="strReview")
    int_sales: str | None = Field(None, alias="intSales")
    int_score: str | None = Field(None, alias="intScore")

    str_album_thumb: str | None = Field(None, alias="strAlbumThumb")
    str_album_back: str | None = Field(None, alias="strAlbumBack")
    str_album_cd_art: str | None = Field(None, alias="strAlbumCDart")


class AudioDBTrack(AudioDBBase):
    id_track: str | None = Field(None, alias="idTrack")
    str_track: str | None = Field(None, alias="strTrack")
    str_album: str | None = Field(None, alias="strAlbum")
    str_artist: str | None = Field(None, alias="strArtist")
    id_album: str | None = Field(None, alias="idAlbum")
    id_artist: str | None = Field(None, alias="idArtist")
    str_musicbrainz_id: str | None = Field(None, alias="strMusicBrainzID")
    str_isrc: str | None = Field(None, alias="strISRC")
    int_track_number: str | None = Field(None, alias="intTrackNumber")
    int_duration: str | None = Field(None, alias="intDuration")  # milliseconds
    str_genre: str | None = Field(None, alias="strGenre")
    str_mood: str | None = Field(None, alias="strMood")
    str_description_en: str | None = _localized("Description", "EN")
    str_track_thumb: str | None = Field(None, alias="strTrackThumb")
    str_music_vid: str | None = Field(None, alias="strMusicVid")
    str_music_vid_director: str | None = Field(None, alias="strMusicVidDirector")

    # Audio features, available for some tracks
    int_tempo: str | None = Field(None, alias="intTempo")
    str_key: str | None = Field(None, alias="strKey")
    str_time_signature: str | None = Field(None, alias="strTimeSignature")
    int_energy: str | None = Field(None, alias="intEnergy")
    int_danceability: str | None = Field(None, alias="intDanceability")
    int_valence: str | None = Field(None, alias="intValence")
    int_acousticness: str | None = Field(None, alias="intAcousticness")
    int_instrumentalness: str | None = Field(None, alias="intInstrumentalness")


async def _get(endpoint: str, key: str, **params: str) -> list[dict]:
    """Return the list under `key`, empty when nothing matches."""
    data = await _api.get(
        f"/{endpoint}.php",
        params,
        secret_path=f"/{settings.theaudiodb_api_key or PUBLIC_TEST_KEY}",
    )
    # "No result" is either a null list or an empty body.
    return (data or {}).get(key) or []


async def search_artists(query: str) -> list[AudioDBArtist]:
    """Search TheAudioDB for artists by name."""
    return [AudioDBArtist(**a) for a in await _get("search", "artists", s=query)]


async def get_artist(artist_id: str) -> AudioDBArtist | None:
    """Get an artist by TheAudioDB ID."""
    artists = await _get("artist", "artists", i=artist_id)
    return AudioDBArtist(**artists[0]) if artists else None


async def get_artist_albums(artist_id: str) -> list[AudioDBAlbum]:
    """Get all albums by an artist."""
    return [AudioDBAlbum(**a) for a in await _get("album", "album", i=artist_id)]


async def search_albums(query: str, artist: str) -> list[AudioDBAlbum]:
    """Search TheAudioDB for an album. The API needs the artist too."""
    albums = await _get("searchalbum", "album", s=artist, a=query)
    return [AudioDBAlbum(**a) for a in albums]


async def get_album_tracks(album_id: str) -> list[AudioDBTrack]:
    """Get all tracks from an album."""
    return [AudioDBTrack(**t) for t in await _get("track", "track", m=album_id)]


async def search_tracks(query: str, artist: str) -> list[AudioDBTrack]:
    """Search TheAudioDB for a track. The API needs the artist too."""
    tracks = await _get("searchtrack", "track", s=artist, t=query)
    return [AudioDBTrack(**t) for t in tracks]


async def get_artist_videos(artist_id: str) -> list[dict]:
    """Get music videos for an artist."""
    return [
        {
            "id_track": v.get("idTrack"),
            "track": v.get("strTrack"),
            "video_url": v.get("strMusicVid"),
            "thumbnail_url": v.get("strTrackThumb"),
        }
        for v in await _get("mvid", "mvids", i=artist_id)
    ]
