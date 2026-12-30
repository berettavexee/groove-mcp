"""groove-mcp — MCP server for music metadata search.

Sources: Deezer, ListenBrainz, MusicBrainz, Cover Art Archive, iTunes, LRCLIB,
TheAudioDB, Wikipedia, and optionally Genius and Last.fm.

Tools return plain data: `registry.tool` turns it into JSON and reports errors.
"""

from typing import Any, Literal

from . import (
    cache,
    coverart,
    deezer,
    genius,
    itunes,
    lastfm,
    listenbrainz,
    lrclib,
    music,
    musicbrainz,
    playlist,
    theaudiodb,
    wikipedia,
)
from .config import settings
from .errors import NotFoundError
from .registry import build_server, tool

# What to know about each group of tools; only those exposed are mentioned.
INSTRUCTIONS = {
    "music": """\
Start with music_track_lookup, music_album_lookup or music_artist_lookup: a single
call merges Deezer, MusicBrainz, lyrics, Wikipedia and more, and returns the IDs
needed by the source-specific tools, if any.
For a playlist, choose the songs, the albums, the artists or a style:
music_playlist_build does the rest in one call.""",
    "deezer": """\
Deezer lists are shortened: "readable": false marks unavailable tracks, and the
deezer_*_info tools give links and images.""",
    "musicbrainz": """\
MusicBrainz allows one request per second, so its tools can take a few seconds.""",
}

TimeRange = Literal[
    "this_week",
    "this_month",
    "this_year",
    "week",
    "month",
    "quarter",
    "half_yearly",
    "year",
    "all_time",
]


# --- Unified lookups across catalogs ---


@tool()
async def music_track_lookup(
    title: str | None = None,
    artist: str | None = None,
    isrc: str | None = None,
    lyrics: bool = False,
):
    """Get everything about a track in one call, merged from several catalogs.

    Returns album, dates, label, genres, BPM, credits (producers, writers...),
    cover, lyrics availability and the IDs to use with the other tools.
    `sources` tells what each catalog answered.

    Args:
        title: Track title. Required without an ISRC.
        artist: Artist name, strongly advised with a title.
        isrc: ISRC code, the most reliable identifier.
        lyrics: Also return the full plain-text lyrics.
    """
    return await music.lookup_track(title, artist, isrc, lyrics)


@tool()
async def music_album_lookup(
    title: str | None = None,
    artist: str | None = None,
    upc: str | None = None,
    lang: str = "en",
):
    """Get everything about an album in one call, merged from several catalogs.

    Returns type, original release date, label, genres, tracklist, cover,
    Wikipedia summary, external links and IDs.

    Args:
        title: Album title. Required without a UPC.
        artist: Artist name, strongly advised with a title.
        upc: UPC/EAN barcode, the most reliable identifier.
        lang: Language of the Wikipedia summary, e.g. "fr".
    """
    return await music.lookup_album(title, artist, upc, lang)


@tool()
async def music_artist_lookup(name: str, lang: str = "en", limit: int = 10):
    """Get everything about an artist in one call, merged from several catalogs.

    Returns biography, origin, genres, studio albums, top tracks, similar
    artists, external links and IDs. `homonyms` lists others with the same name.

    Args:
        name: Artist or band name. To choose a homonym, add words of its description,
            its genre, its country or its `deezer_id`: "Jupiter (visual kei)".
        lang: Language of the Wikipedia biography, e.g. "fr".
        limit: Maximum number of top tracks and similar artists.
    """
    return await music.lookup_artist(name, lang, limit)


@tool(read_only=False)
async def music_playlist_build(
    artists: list[str] | None = None,
    tracks: list[str] | None = None,
    albums: list[str] | None = None,
    tracks_per_album: int = 2,
    style: str | None = None,
    duration_minutes: int | None = None,
    similar: int | None = None,
    favorites: list[str] | None = None,
    exclude: list[str] | None = None,
    since: int | None = None,
    until: int | None = None,
    name: str | None = None,
    save: bool = True,
    import_to: str | None = None,
):
    """Build a playlist in one call, and save it as a CSV file.

    Give `tracks` to choose the songs yourself: this tool finds and checks them. Give
    `albums`, e.g. the best ones of a year, to have the most popular tracks of each.
    Give `artists` or a `style` to have popular studio tracks picked, alternating
    artists. With several of them, `tracks` come first, then `albums`. Unavailable
    tracks and duplicates are left out. The file has the ISRCs: services such as TuneMyMusic or Soundiiz can
    import it into a streaming account.

    Args:
        artists: Names of the artists to pick tracks from. To choose a homonym, add
            a genre, a country or a description in English: "Jupiter (visual kei)".
        tracks: Songs written "Artist - Title", in playing order (200 at most). The
            usual version is taken, unless you add one: "Title (Extended Mix)".
        albums: Albums written "Artist - Title", in playing order (100 at most). The
            original edition is taken, unless you name another: "Title (Deluxe)".
            Censored versions are avoided. Add the year to an album named after its
            artist: "Weezer - Weezer (1994)".
        tracks_per_album: Number of tracks of each album, the most popular first.
        style: Genre or theme, e.g. "thrash metal": artists come from the public
            playlists with this name. Short and common names work best.
        duration_minutes: Duration to reach (10-600), 120 by default. If `tracks` and
            `albums` are longer, those out of the period then the last ones are in `left_out`:
            give some spare songs at the end. By default, all of them are kept.
        similar: Number of artists similar to `artists` to add (0-30). By default
            10, or 0 with a `style`. Use 0 when `artists` is already the complete list.
        favorites: Artists given twice as many tracks as the others. By default,
            `artists` are favored over the similar ones.
        exclude: Names of the artists to leave out.
        since: First year of the period, based on original release dates.
        until: Last year of the period. `tracks` and `albums` are kept even out of the
            period, and listed in `outside_period`.
        name: Name of the playlist and of its file.
        save: Write the file. An existing file is never overwritten.
        import_to: Streaming service of the user, e.g. "Deezer" or "Spotify". Only when
            the user asks for a link or an import: the playlist is sent to Soundiiz.
            Give `import_links` to the user, who opens them within 24 hours to confirm.
    """
    return await playlist.build(
        artists=artists,
        tracks=tracks,
        albums=albums,
        tracks_per_album=tracks_per_album,
        style=style,
        duration_minutes=duration_minutes,
        similar=similar,
        favorites=favorites,
        exclude=exclude,
        since=since,
        until=until,
        name=name,
        save=save,
        import_to=import_to,
    )


# --- Deezer tools (no auth required) ---


def _slim(result: Any, keep: frozenset[str] = frozenset()) -> Any:
    """Trim a Deezer response, unless DEEZER_RAW_OUTPUT is set."""

    def dump(value: Any) -> Any:
        is_model = isinstance(value, deezer.DeezerModel)
        return value.model_dump() if is_model else value

    result = [dump(i) for i in result] if isinstance(result, list) else dump(result)
    return result if settings.deezer_raw_output else deezer.slim(result, keep)


@tool()
async def deezer_search(
    query: str, entity: str = "track", limit: int = 25, index: int = 0
):
    """Search Deezer using the normalized response model.

    Args:
        query: Search query string.
        entity: One of "track", "album", "artist", "playlist", "podcast" or
            "radio".
        limit: Maximum number of results (1-100).
        index: Pagination offset.
    """
    return _slim(await deezer.search(query, entity, limit, index))


@tool()
async def deezer_track_info(track_id: int):
    """Get normalized Deezer track metadata: BPM, ISRC, duration, artist, album.

    Args:
        track_id: Deezer track ID.
    """
    return _slim(await deezer.get_track(track_id), keep=frozenset({"preview"}))


@tool()
async def deezer_album_info(album_id: int):
    """Get normalized Deezer album metadata: tracks, label, release, covers.

    Args:
        album_id: Deezer album ID.
    """
    return _slim(await deezer.get_album(album_id))


@tool()
async def deezer_artist_info(artist_id: int):
    """Get normalized Deezer artist metadata: name, picture, fans, albums.

    Args:
        artist_id: Deezer artist ID.
    """
    return _slim(await deezer.get_artist(artist_id))


@tool()
async def deezer_artist_top(artist_id: int, limit: int = 10, index: int = 0):
    """Get an artist's top tracks as a normalized JSON array.

    Args:
        artist_id: Deezer artist ID.
        limit: Maximum number of tracks (1-100).
        index: Pagination offset.
    """
    return _slim(await deezer.get_artist_top(artist_id, limit, index))


@tool()
async def deezer_artist_albums(artist_id: int, limit: int = 25, index: int = 0):
    """Get an artist's albums with pagination metadata.

    Args:
        artist_id: Deezer artist ID.
        limit: Maximum number of albums (1-100).
        index: Pagination offset.
    """
    return _slim(await deezer.get_artist_albums_data(artist_id, limit, index))


@tool()
async def deezer_artist_related(artist_id: int, limit: int = 25, index: int = 0):
    """Get artists related to a Deezer artist, with pagination metadata.

    Args:
        artist_id: Deezer artist ID.
        limit: Maximum number of artists (1-100).
        index: Pagination offset.
    """
    return _slim(await deezer.get_artist_related(artist_id, limit, index))


@tool()
async def deezer_artist_playlists(artist_id: int, limit: int = 25, index: int = 0):
    """Get playlists associated with a Deezer artist.

    Args:
        artist_id: Deezer artist ID.
        limit: Maximum number of playlists (1-100).
        index: Pagination offset.
    """
    return _slim(await deezer.get_artist_playlists(artist_id, limit, index))


@tool()
async def deezer_artist_radio(artist_id: int, limit: int = 50, index: int = 0):
    """Get tracks from an artist's Deezer radio.

    Args:
        artist_id: Deezer artist ID.
        limit: Maximum number of tracks (1-100).
        index: Pagination offset.
    """
    return _slim(await deezer.get_artist_radio(artist_id, limit, index))


@tool()
async def deezer_album_tracks(album_id: int, limit: int = 50, index: int = 0):
    """Get an album's tracks with pagination metadata.

    Args:
        album_id: Deezer album ID.
        limit: Maximum number of tracks (1-100).
        index: Pagination offset.
    """
    return _slim(await deezer.get_album_tracks(album_id, limit, index))


@tool()
async def deezer_playlist_info(playlist_id: int):
    """Get Deezer playlist metadata, including fans and creator.

    Args:
        playlist_id: Deezer playlist ID.
    """
    return _slim(await deezer.get_playlist(playlist_id))


@tool()
async def deezer_playlist_tracks(playlist_id: int, limit: int = 50, index: int = 0):
    """Get a playlist's tracks with pagination metadata.

    Args:
        playlist_id: Deezer playlist ID.
        limit: Maximum number of tracks (1-100).
        index: Pagination offset.
    """
    return _slim(await deezer.get_playlist_tracks(playlist_id, limit, index))


@tool()
async def deezer_radio_info(radio_id: int):
    """Get metadata for a Deezer radio.

    Args:
        radio_id: Deezer radio ID.
    """
    return _slim(await deezer.get_radio(radio_id))


@tool()
async def deezer_radio_tracks(radio_id: int, limit: int = 50, index: int = 0):
    """Get tracks from a Deezer radio.

    Args:
        radio_id: Deezer radio ID.
        limit: Maximum number of tracks (1-100).
        index: Pagination offset.
    """
    return _slim(await deezer.get_radio_tracks(radio_id, limit, index))


@tool()
async def deezer_chart(genre_id: int = 0):
    """Get all Deezer chart categories: tracks, albums, artists, playlists, podcasts.

    Args:
        genre_id: Deezer genre ID; 0 means all genres.
    """
    return _slim(await deezer.get_chart(genre_id))


@tool()
async def deezer_artist_overview(
    artist_id: int,
    include: list[str] | None = None,
    limit: int = 10,
    index: int = 0,
):
    """Aggregate artist info and selected resources in one call.

    Args:
        artist_id: Deezer artist ID.
        include: Any of "top", "albums", "related", "playlists", "radio".
            Defaults to ["top", "albums", "related"].
        limit: Maximum items per selected collection (1-100).
        index: Pagination offset applied to selected collections.
    """
    return _slim(await deezer.get_artist_overview(artist_id, include, limit, index))


@tool()
async def deezer_album_overview(
    album_id: int,
    include: list[str] | None = None,
    limit: int = 50,
    index: int = 0,
):
    """Aggregate album metadata, tracks and full artist information.

    Args:
        album_id: Deezer album ID.
        include: Any of "tracks" and "artist". Defaults to both.
        limit: Maximum number of tracks (1-100).
        index: Track pagination offset.
    """
    result = _slim(await deezer.get_album_overview(album_id, include, limit, index))
    if "tracks" in result and not settings.deezer_raw_output:
        # The album embeds a poorer copy of the same tracklist.
        result["album"].pop("tracks", None)
    return result


@tool()
async def deezer_track_overview(track_id: int, include: list[str] | None = None):
    """Aggregate track metadata and full album/artist information.

    Args:
        track_id: Deezer track ID.
        include: Any of "album" and "artist". Defaults to both.
    """
    return _slim(await deezer.get_track_overview(track_id, include))


@tool()
async def deezer_get(
    path: str,
    params: dict[str, str | int | float | bool] | None = None,
):
    """Get untrimmed JSON from any allowed public Deezer catalog GET endpoint.

    Covers genres, radios, charts, editorials, podcasts, episodes and fans.
    User libraries/profiles, OAuth endpoints and credentials are forbidden.

    Args:
        path: Relative API path, for example "/artist/27/related",
            "/genre/113/artists", "/podcast/6125205/episodes",
            "/track/isrc:GBDUW0000053" or "/album/upc:724384960650". Absolute "next" URLs are not accepted;
            use "index" for pagination.
        params: Optional public parameters: "q", "limit", "index", "strict"
            and "ordering".
    """
    return await deezer.get_public(path, params)


# --- Last.fm tools (only exposed with an API key, which is now a paid feature) ---


@tool()
async def lastfm_search_tracks(query: str, limit: int = 25):
    """Search Last.fm for tracks.

    Args:
        query: Search query string.
        limit: Maximum number of results.
    """
    return await lastfm.search_tracks(query, limit)


@tool()
async def lastfm_search_artists(query: str, limit: int = 25):
    """Search Last.fm for artists.

    Args:
        query: Search query string.
        limit: Maximum number of results.
    """
    return await lastfm.search_artists(query, limit)


@tool()
async def lastfm_track_info(artist: str, track: str):
    """Get Last.fm track info: tags, listeners, playcount, wiki.

    Args:
        artist: Artist name.
        track: Track name.
    """
    return await lastfm.get_track_info(artist, track)


@tool()
async def lastfm_artist_info(artist: str):
    """Get Last.fm artist info: bio, tags, similar artists, listener stats.

    Args:
        artist: Artist name.
    """
    return await lastfm.get_artist_info(artist)


@tool()
async def lastfm_album_info(artist: str, album: str):
    """Get Last.fm album info: tags, wiki, tracklist, stats.

    Args:
        artist: Artist name.
        album: Album name.
    """
    return await lastfm.get_album_info(artist, album)


@tool()
async def lastfm_similar_tracks(artist: str, track: str, limit: int = 10):
    """Get tracks similar to a given track on Last.fm.

    Args:
        artist: Artist name.
        track: Track name.
        limit: Maximum number of results.
    """
    return await lastfm.get_similar_tracks(artist, track, limit)


@tool()
async def lastfm_similar_artists(artist: str, limit: int = 10):
    """Get artists similar to a given artist on Last.fm.

    Args:
        artist: Artist name.
        limit: Maximum number of results.
    """
    return await lastfm.get_similar_artists(artist, limit)


# --- MusicBrainz tools (no auth required) ---


@tool()
async def musicbrainz_search_recordings(query: str, limit: int = 10, offset: int = 0):
    """Search MusicBrainz for recordings (tracks).

    Query syntax examples:
      'recording:"One More Time" AND artist:"Daft Punk"'
      'isrc:GBDUW0000053'

    Args:
        query: MusicBrainz query string.
        limit: Maximum number of results (1-100).
        offset: Pagination offset.
    """
    return await musicbrainz.search_recordings(query, limit, offset)


@tool()
async def musicbrainz_search_releases(query: str, limit: int = 10, offset: int = 0):
    """Search MusicBrainz for releases (albums).

    Args:
        query: MusicBrainz query string.
        limit: Maximum number of results (1-100).
        offset: Pagination offset.
    """
    return await musicbrainz.search_releases(query, limit, offset)


@tool()
async def musicbrainz_search_artists(query: str, limit: int = 10, offset: int = 0):
    """Search MusicBrainz for artists.

    Args:
        query: MusicBrainz query string.
        limit: Maximum number of results (1-100).
        offset: Pagination offset.
    """
    return await musicbrainz.search_artists(query, limit, offset)


@tool()
async def musicbrainz_recording_info(mbid: str):
    """Get a MusicBrainz recording: artists, ISRCs, genres, first releases, credits.

    Credits cover producers, performers with their instrument, writers, etc.

    Args:
        mbid: MusicBrainz recording ID (UUID).
    """
    return await musicbrainz.get_recording(mbid)


@tool()
async def musicbrainz_release_info(mbid: str):
    """Get a MusicBrainz release (one edition of an album): label, barcode, tracklist.

    Args:
        mbid: MusicBrainz release ID (UUID).
    """
    return await musicbrainz.get_release(mbid)


@tool()
async def musicbrainz_release_group_info(mbid: str):
    """Get a MusicBrainz release group (an album, all editions together).

    Returns type, original release date, genres and external links.

    Args:
        mbid: MusicBrainz release group ID (UUID).
    """
    return await musicbrainz.get_release_group(mbid)


@tool()
async def musicbrainz_artist_info(mbid: str):
    """Get a MusicBrainz artist: origin, life span, aliases, genres, external links.

    Args:
        mbid: MusicBrainz artist ID (UUID).
    """
    return await musicbrainz.get_artist(mbid)


@tool()
async def musicbrainz_artist_discography(
    artist_mbid: str,
    type: Literal["album", "single", "ep", "broadcast", "other"] | None = "album",
    limit: int = 50,
    offset: int = 0,
):
    """Get an artist's discography, one entry per album rather than per edition.

    `secondary_types` tells live albums, compilations and remixes apart.

    Args:
        artist_mbid: MusicBrainz artist ID (UUID).
        type: Primary type to list, or null for all of them.
        limit: Maximum number of entries (1-100).
        offset: Pagination offset.
    """
    return await musicbrainz.get_artist_release_groups(artist_mbid, type, limit, offset)


@tool()
async def musicbrainz_lookup_isrc(isrc: str):
    """Find MusicBrainz recordings by ISRC code.

    ISRC is the international standard recording code — useful for
    cross-referencing Deezer/Spotify tracks with MusicBrainz data.

    Args:
        isrc: ISRC code (e.g. "GBDUW0000053").
    """
    return await musicbrainz.get_recordings_by_isrc(isrc)


# --- Cover Art Archive tools (no auth required) ---


@tool()
async def coverart_get(
    release_mbid: str | None = None, release_group_mbid: str | None = None
):
    """Get cover art (front, back, booklet...) for a MusicBrainz album.

    Args:
        release_mbid: MBID of a release, for the art of one edition.
        release_group_mbid: MBID of a release group, for the art of any edition.
            Used when release_mbid is missing.
    """
    if release_mbid:
        return await coverart.get_cover_art(release_mbid)
    if release_group_mbid:
        return await coverart.get_cover_art_by_release_group(release_group_mbid)
    raise ValueError("Provide release_mbid or release_group_mbid")


@tool()
async def coverart_front_url(release_mbid: str, size: int = 500):
    """Build the front cover URL of a MusicBrainz release, without checking it exists.

    Args:
        release_mbid: MusicBrainz release MBID (UUID).
        size: Image size in pixels (250, 500 or 1200).
    """
    return {"url": coverart.front_cover_url(release_mbid, size)}


# --- iTunes Search API tools (no auth required) ---


@tool()
async def itunes_search_tracks(query: str, limit: int = 25, country: str = "US"):
    """Search iTunes for tracks. Returns previews, prices, genres.

    Args:
        query: Search query string.
        limit: Maximum number of results (1-200).
        country: ISO country code (e.g. "US", "FR", "GB").
    """
    return await itunes.search_tracks(query, limit, country)


@tool()
async def itunes_search_albums(query: str, limit: int = 25, country: str = "US"):
    """Search iTunes for albums.

    Args:
        query: Search query string.
        limit: Maximum number of results (1-200).
        country: ISO country code (e.g. "US", "FR", "GB").
    """
    return await itunes.search_albums(query, limit, country)


@tool()
async def itunes_search_artists(query: str, limit: int = 25, country: str = "US"):
    """Search iTunes for artists.

    Args:
        query: Search query string.
        limit: Maximum number of results (1-200).
        country: ISO country code (e.g. "US", "FR", "GB").
    """
    return await itunes.search_artists(query, limit, country)


@tool()
async def itunes_album_tracks(album_id: int, country: str = "US"):
    """Get all tracks from an iTunes album.

    Args:
        album_id: iTunes album (collection) ID.
        country: ISO country code (e.g. "US", "FR", "GB").
    """
    return await itunes.get_album_tracks(album_id, country)


@tool()
async def itunes_artist_albums(artist_id: int, limit: int = 25, country: str = "US"):
    """Get all albums from an iTunes artist.

    Args:
        artist_id: iTunes artist ID.
        limit: Maximum number of albums.
        country: ISO country code (e.g. "US", "FR", "GB").
    """
    return await itunes.get_artist_albums(artist_id, limit, country)


# --- ListenBrainz tools (free, open source — MetaBrainz Foundation) ---


@tool()
async def listenbrainz_user_stats(username: str):
    """Get listening stats for a ListenBrainz user: total listens, top artists, top tracks.

    Args:
        username: ListenBrainz username.
    """
    return await listenbrainz.get_user_stats(username)


@tool()
async def listenbrainz_user_top_artists(
    username: str, limit: int = 10, time_range: TimeRange = "all_time"
):
    """Get a ListenBrainz user's top artists.

    Args:
        username: ListenBrainz username.
        limit: Maximum number of artists (max 100).
        time_range: Period covered.
    """
    return await listenbrainz.get_user_top_artists(username, limit, time_range)


@tool()
async def listenbrainz_user_top_tracks(
    username: str, limit: int = 10, time_range: TimeRange = "all_time"
):
    """Get a ListenBrainz user's top tracks.

    Args:
        username: ListenBrainz username.
        limit: Maximum number of tracks (max 100).
        time_range: Period covered.
    """
    return await listenbrainz.get_user_top_tracks(username, limit, time_range)


@tool()
async def listenbrainz_user_playing_now(username: str):
    """Get what a ListenBrainz user is currently listening to.

    Args:
        username: ListenBrainz username.
    """
    listen = await listenbrainz.get_user_listening_now(username)
    return listen or {"message": f"{username} is not listening to anything right now"}


@tool()
async def listenbrainz_user_recent_listens(username: str, limit: int = 10):
    """Get a ListenBrainz user's recent listening history.

    Args:
        username: ListenBrainz username.
        limit: Maximum number of listens (max 100).
    """
    return await listenbrainz.get_user_recent_listens(username, limit)


@tool()
async def listenbrainz_sitewide_top_artists(
    limit: int = 10, time_range: TimeRange = "this_week"
):
    """Get the most listened artists across all of ListenBrainz.

    Args:
        limit: Maximum number of artists (max 100).
        time_range: Period covered.
    """
    return await listenbrainz.get_sitewide_top_artists(limit, time_range)


@tool()
async def listenbrainz_sitewide_top_tracks(
    limit: int = 10, time_range: TimeRange = "this_week"
):
    """Get the most listened tracks across all of ListenBrainz.

    Args:
        limit: Maximum number of tracks (max 100).
        time_range: Period covered.
    """
    return await listenbrainz.get_sitewide_top_tracks(limit, time_range)


@tool()
async def listenbrainz_similar_artists(artist_mbid: str, limit: int = 10):
    """Get similar artists, based on what people listen to in the same session.

    Args:
        artist_mbid: MusicBrainz artist ID (UUID).
        limit: Maximum number of artists (max 100).
    """
    return await listenbrainz.get_similar_artists(artist_mbid, limit)


@tool()
async def listenbrainz_artist_top_recordings(artist_mbid: str, limit: int = 10):
    """Get an artist's most listened recordings, with listen and listener counts.

    Needs LISTENBRAINZ_TOKEN.

    Args:
        artist_mbid: MusicBrainz artist ID (UUID).
        limit: Maximum number of recordings (max 100).
    """
    return await listenbrainz.get_artist_top_recordings(artist_mbid, limit)


@tool()
async def listenbrainz_metadata_lookup(recording_name: str, artist_name: str):
    """Find a recording by name: MBIDs, ISRCs, year, tags and credits.

    Args:
        recording_name: Name of the recording/track.
        artist_name: Name of the artist.
    """
    result = await listenbrainz.get_metadata_for_recording(recording_name, artist_name)
    if result is None:
        raise NotFoundError(f"No recording {recording_name!r} by {artist_name!r}")
    return result


@tool()
async def listenbrainz_search_recordings(query: str, limit: int = 10):
    """Search for recordings using ListenBrainz Labs fuzzy search (MusicBrainz data).

    Args:
        query: Search query (e.g. "Daft Punk One More Time").
        limit: Maximum number of results.
    """
    return await listenbrainz.search_recordings(query, limit)


# --- Genius tools (only exposed with an access token, which is free) ---


@tool()
async def genius_search_songs(query: str, limit: int = 10):
    """Search Genius for songs. Returns lyrics URLs, annotations count, artist info.

    Args:
        query: Search query (e.g. "Daft Punk One More Time").
        limit: Maximum number of results (max 20).
    """
    return await genius.search_songs(query, limit)


@tool()
async def genius_song_info(song_id: int):
    """Get a Genius song: release date, credits, samples, covers and remixes.

    `relationships` lists what the song samples or interpolates, and the songs
    sampling, covering or remixing it. No other source has this information.

    Args:
        song_id: Genius song ID.
    """
    return await genius.get_song(song_id)


@tool()
async def genius_song_annotations(song_id: int, limit: int = 20):
    """Get the annotated lyrics of a Genius song, with their explanations.

    Args:
        song_id: Genius song ID.
        limit: Maximum number of annotated passages (max 50).
    """
    return await genius.get_song_annotations(song_id, limit)


@tool()
async def genius_artist_info(artist_id: int):
    """Get Genius artist info: bio, social links, followers.

    Args:
        artist_id: Genius artist ID.
    """
    return await genius.get_artist(artist_id)


@tool()
async def genius_artist_songs(
    artist_id: int, limit: int = 20, sort: Literal["popularity", "title"] = "popularity"
):
    """Get songs by a Genius artist.

    Args:
        artist_id: Genius artist ID.
        limit: Maximum number of songs (max 50).
        sort: Sort order.
    """
    return await genius.get_artist_songs(artist_id, limit, sort)


# --- LRCLIB tools (free, no auth required) ---


def _lyrics(track: lrclib.LRCLIBTrack, with_text: bool = True) -> dict:
    data = track.model_dump(exclude_none=True)
    if not with_text:
        data["has_plain_lyrics"] = bool(data.pop("plain_lyrics", None))
        data["has_synced_lyrics"] = bool(data.pop("synced_lyrics", None))
    return data


@tool()
async def lrclib_search_lyrics(
    query: str,
    artist_name: str | None = None,
    album_name: str | None = None,
    limit: int = 10,
    include_lyrics: bool = False,
):
    """Search LRCLIB for lyrics. Returns matches with their ID, for lrclib_get_lyrics.

    Args:
        query: Track name, or free text when no filter is given.
        artist_name: Optional artist name filter.
        album_name: Optional album name filter.
        limit: Maximum number of results.
        include_lyrics: Return the lyrics of every match, which can be very long.
    """
    result = await lrclib.search_lyrics(query, artist_name, album_name, limit)
    return [_lyrics(track, include_lyrics) for track in result]


@tool()
async def lrclib_get_lyrics(
    track_name: str | None = None,
    artist_name: str | None = None,
    album_name: str | None = None,
    duration: float | None = None,
    lyrics_id: int | None = None,
    format: Literal["both", "plain", "synced"] = "both",
):
    """Get synchronized (LRC) and plain-text lyrics, by track or by LRCLIB ID.

    Args:
        track_name: Name of the track. Required without lyrics_id.
        artist_name: Name of the artist. Required without lyrics_id.
        album_name: Optional album name for better matching.
        duration: Optional track duration in seconds for better matching.
        lyrics_id: LRCLIB ID, from lrclib_search_lyrics.
        format: Lyrics to return.
    """
    if lyrics_id is not None:
        track = await lrclib.get_lyrics_by_id(lyrics_id)
    elif track_name and artist_name:
        track = await lrclib.get_lyrics(track_name, artist_name, album_name, duration)
    else:
        raise ValueError("Provide track_name and artist_name, or lyrics_id")
    if track is None:
        raise NotFoundError("Lyrics not found")
    data = _lyrics(track)
    if format != "both":
        data.pop("synced_lyrics" if format == "plain" else "plain_lyrics", None)
    return data


# --- TheAudioDB tools (works with the public test key) ---


@tool()
async def theaudiodb_search_artists(query: str):
    """Search TheAudioDB for artists. Returns bio, genre, artwork, social links.

    Args:
        query: Artist name to search.
    """
    return await theaudiodb.search_artists(query)


@tool()
async def theaudiodb_artist_info(artist_id: str):
    """Get detailed TheAudioDB artist info: bio, genre, country, artwork URLs.

    Args:
        artist_id: TheAudioDB artist ID.
    """
    artist = await theaudiodb.get_artist(artist_id)
    if artist is None:
        raise NotFoundError(f"No TheAudioDB artist {artist_id}")
    return artist


@tool()
async def theaudiodb_artist_albums(artist_id: str):
    """Get all albums by a TheAudioDB artist.

    Args:
        artist_id: TheAudioDB artist ID.
    """
    return await theaudiodb.get_artist_albums(artist_id)


@tool()
async def theaudiodb_search_albums(query: str, artist: str):
    """Search TheAudioDB for an album: artwork, label, description, review.

    Args:
        query: Album name to search.
        artist: Artist name.
    """
    return await theaudiodb.search_albums(query, artist)


@tool()
async def theaudiodb_album_tracks(album_id: str):
    """Get all tracks from a TheAudioDB album.

    Args:
        album_id: TheAudioDB album ID.
    """
    return await theaudiodb.get_album_tracks(album_id)


@tool()
async def theaudiodb_search_tracks(query: str, artist: str):
    """Search TheAudioDB for a track: music video, and sometimes tempo, key, energy...

    Args:
        query: Track name to search.
        artist: Artist name.
    """
    return await theaudiodb.search_tracks(query, artist)


@tool()
async def theaudiodb_artist_videos(artist_id: str):
    """Get the music videos of a TheAudioDB artist.

    Args:
        artist_id: TheAudioDB artist ID.
    """
    return await theaudiodb.get_artist_videos(artist_id)


# --- Wikipedia tools (no auth required) ---


@tool()
async def wikipedia_artist(artist_mbid: str, lang: str = "en"):
    """Get the Wikipedia introduction about an artist, from their MusicBrainz ID.

    Args:
        artist_mbid: MusicBrainz artist ID (UUID).
        lang: Wikipedia language, e.g. "fr". Falls back to English.
    """
    return await wikipedia.get_artist_summary(artist_mbid, lang)


@tool()
async def wikipedia_album(release_group_mbid: str, lang: str = "en"):
    """Get the Wikipedia introduction about an album, from its MusicBrainz ID.

    Args:
        release_group_mbid: MusicBrainz release group ID (UUID).
        lang: Wikipedia language, e.g. "fr". Falls back to English.
    """
    return await wikipedia.get_album_summary(release_group_mbid, lang)


# --- Cache management tools ---


@tool(local=True)
async def cache_stats():
    """Get cache statistics: total entries, size, breakdown by service."""
    return cache.get_cache().stats()


@tool(read_only=False, destructive=True, local=True)
async def cache_clear(service: str | None = None):
    """Clear cache entries. Optionally filter by service name.

    Args:
        service: Optional service name (e.g. "deezer", "musicbrainz").
            If not provided, clears ALL cache entries.
    """
    return {"deleted": cache.get_cache().clear(service), "service": service or "all"}


@tool(read_only=False, destructive=True, local=True)
async def cache_clear_expired():
    """Remove expired entries, otherwise kept as a fallback when an API is down."""
    return {"deleted": cache.get_cache().clear_expired()}


mcp = build_server(settings, INSTRUCTIONS)


def main() -> None:
    """Entry point for the groove-mcp server."""
    mcp.run("stdio")


if __name__ == "__main__":
    main()
