"""groove-mcp — MCP server for music metadata search.

Sources: Deezer, Last.fm, ListenBrainz, MusicBrainz, Cover Art Archive,
iTunes, Genius, LRCLIB, TheAudioDB.
"""

import json

from mcp.server.mcpserver import MCPServer

from . import (
    cache,
    coverart,
    deezer,
    genius,
    itunes,
    lastfm,
    listenbrainz,
    lrclib,
    musicbrainz,
    theaudiodb,
)

mcp = MCPServer("groove-mcp")


# --- Deezer tools (no auth required) ---


@mcp.tool()
async def deezer_search(
    query: str, entity: str = "track", limit: int = 25, index: int = 0
) -> str:
    """Search Deezer using the normalized response model.

    Args:
        query: Search query string.
        entity: One of "track", "album", "artist", "playlist", "podcast" or
            "radio".
        limit: Maximum number of results (1-100).
        index: Pagination offset.
    """
    result = await deezer.search(query, entity, limit, index)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def deezer_track_info(track_id: int) -> str:
    """Get normalized Deezer track metadata: BPM, ISRC, duration, artist, album.

    Args:
        track_id: Deezer track ID.
    """
    result = await deezer.get_track(track_id)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def deezer_album_info(album_id: int) -> str:
    """Get normalized Deezer album metadata: tracks, label, release, covers.

    Args:
        album_id: Deezer album ID.
    """
    result = await deezer.get_album(album_id)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def deezer_artist_info(artist_id: int) -> str:
    """Get normalized Deezer artist metadata: name, picture, fans, albums.

    Args:
        artist_id: Deezer artist ID.
    """
    result = await deezer.get_artist(artist_id)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def deezer_artist_top(artist_id: int, limit: int = 10, index: int = 0) -> str:
    """Get an artist's top tracks as a normalized JSON array.

    Args:
        artist_id: Deezer artist ID.
        limit: Maximum number of tracks (1-100).
        index: Pagination offset.
    """
    result = await deezer.get_artist_top(artist_id, limit, index)
    return json.dumps([t.model_dump() for t in result], indent=2, default=str)


@mcp.tool()
async def deezer_artist_albums(artist_id: int, limit: int = 25, index: int = 0) -> str:
    """Get an artist's albums as raw JSON with pagination metadata.

    Args:
        artist_id: Deezer artist ID.
        limit: Maximum number of albums (1-100).
        index: Pagination offset.
    """
    result = await deezer.get_artist_albums_data(artist_id, limit, index)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_artist_related(artist_id: int, limit: int = 25, index: int = 0) -> str:
    """Get artists related to a Deezer artist, with pagination metadata.

    Args:
        artist_id: Deezer artist ID.
        limit: Maximum number of artists (1-100).
        index: Pagination offset.
    """
    result = await deezer.get_artist_related(artist_id, limit, index)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_artist_playlists(
    artist_id: int, limit: int = 25, index: int = 0
) -> str:
    """Get playlists associated with a Deezer artist.

    Args:
        artist_id: Deezer artist ID.
        limit: Maximum number of playlists (1-100).
        index: Pagination offset.
    """
    result = await deezer.get_artist_playlists(artist_id, limit, index)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_artist_radio(artist_id: int, limit: int = 50, index: int = 0) -> str:
    """Get tracks from an artist's Deezer radio.

    Args:
        artist_id: Deezer artist ID.
        limit: Maximum number of tracks (1-100).
        index: Pagination offset.
    """
    result = await deezer.get_artist_radio(artist_id, limit, index)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_album_tracks(album_id: int, limit: int = 50, index: int = 0) -> str:
    """Get an album's tracks as raw JSON with pagination metadata.

    Args:
        album_id: Deezer album ID.
        limit: Maximum number of tracks (1-100).
        index: Pagination offset.
    """
    result = await deezer.get_album_tracks(album_id, limit, index)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_playlist_info(playlist_id: int) -> str:
    """Get all raw Deezer playlist metadata, including fans and creator.

    Args:
        playlist_id: Deezer playlist ID.
    """
    result = await deezer.get_playlist(playlist_id)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_playlist_tracks(
    playlist_id: int, limit: int = 50, index: int = 0
) -> str:
    """Get a playlist's tracks as raw JSON with pagination metadata.

    Args:
        playlist_id: Deezer playlist ID.
        limit: Maximum number of tracks (1-100).
        index: Pagination offset.
    """
    result = await deezer.get_playlist_tracks(playlist_id, limit, index)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_radio_info(radio_id: int) -> str:
    """Get all raw metadata for a Deezer radio.

    Args:
        radio_id: Deezer radio ID.
    """
    result = await deezer.get_radio(radio_id)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_radio_tracks(radio_id: int, limit: int = 50, index: int = 0) -> str:
    """Get tracks from a Deezer radio.

    Args:
        radio_id: Deezer radio ID.
        limit: Maximum number of tracks (1-100).
        index: Pagination offset.
    """
    result = await deezer.get_radio_tracks(radio_id, limit, index)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_chart(genre_id: int = 0) -> str:
    """Get all Deezer chart categories: tracks, albums, artists, playlists, podcasts.

    Args:
        genre_id: Deezer genre ID; 0 means all genres.
    """
    result = await deezer.get_chart(genre_id)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_artist_overview(
    artist_id: int,
    include: list[str] | None = None,
    limit: int = 10,
    index: int = 0,
) -> str:
    """Aggregate artist info and selected resources in one call.

    Args:
        artist_id: Deezer artist ID.
        include: Any of "top", "albums", "related", "playlists", "radio".
            Defaults to ["top", "albums", "related"].
        limit: Maximum items per selected collection (1-100).
        index: Pagination offset applied to selected collections.
    """
    result = await deezer.get_artist_overview(artist_id, include, limit, index)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_album_overview(
    album_id: int,
    include: list[str] | None = None,
    limit: int = 50,
    index: int = 0,
) -> str:
    """Aggregate album metadata, tracks and full artist information.

    Args:
        album_id: Deezer album ID.
        include: Any of "tracks" and "artist". Defaults to both.
        limit: Maximum number of tracks (1-100).
        index: Track pagination offset.
    """
    result = await deezer.get_album_overview(album_id, include, limit, index)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_track_overview(track_id: int, include: list[str] | None = None) -> str:
    """Aggregate track metadata and full album/artist information.

    Args:
        track_id: Deezer track ID.
        include: Any of "album" and "artist". Defaults to both.
    """
    result = await deezer.get_track_overview(track_id, include)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def deezer_get(
    path: str,
    params: dict[str, str | int | float | bool] | None = None,
) -> str:
    """Get raw JSON from any allowed public Deezer catalog GET endpoint.

    Covers genres, radios, charts, editorials, podcasts, episodes and fans.
    User libraries/profiles, OAuth endpoints and credentials are forbidden.

    Args:
        path: Relative API path, for example "/artist/27/related",
            "/genre/113/artists", "/editorial/106/selection" or
            "/podcast/6125205/episodes". Absolute "next" URLs are not accepted;
            use "index" for pagination.
        params: Optional public parameters: "q", "limit", "index", "strict"
            and "ordering".
    """
    result = await deezer.get_public(path, params)
    return json.dumps(result, indent=2, default=str)


# --- Last.fm tools (API key required) ---


@mcp.tool()
async def lastfm_search_tracks(query: str, limit: int = 25) -> str:
    """Search Last.fm for tracks.

    Args:
        query: Search query string.
        limit: Maximum number of results.
    """
    result = await lastfm.search_tracks(query, limit)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def lastfm_search_artists(query: str, limit: int = 25) -> str:
    """Search Last.fm for artists.

    Args:
        query: Search query string.
        limit: Maximum number of results.
    """
    result = await lastfm.search_artists(query, limit)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def lastfm_track_info(artist: str, track: str) -> str:
    """Get Last.fm track info: tags, listeners, playcount, wiki, similar tracks.

    Args:
        artist: Artist name.
        track: Track name.
    """
    result = await lastfm.get_track_info(artist, track)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def lastfm_artist_info(artist: str) -> str:
    """Get Last.fm artist info: bio, tags, similar artists, listener stats.

    Args:
        artist: Artist name.
    """
    result = await lastfm.get_artist_info(artist)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def lastfm_album_info(artist: str, album: str) -> str:
    """Get Last.fm album info: tags, wiki, tracklist, stats.

    Args:
        artist: Artist name.
        album: Album name.
    """
    result = await lastfm.get_album_info(artist, album)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def lastfm_similar_tracks(artist: str, track: str, limit: int = 10) -> str:
    """Get tracks similar to a given track on Last.fm.

    Args:
        artist: Artist name.
        track: Track name.
        limit: Maximum number of results.
    """
    result = await lastfm.get_similar_tracks(artist, track, limit)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def lastfm_similar_artists(artist: str, limit: int = 10) -> str:
    """Get artists similar to a given artist on Last.fm.

    Args:
        artist: Artist name.
        limit: Maximum number of results.
    """
    result = await lastfm.get_similar_artists(artist, limit)
    return json.dumps(result, indent=2, default=str)


# --- MusicBrainz tools (no auth required) ---


@mcp.tool()
async def musicbrainz_search_recordings(query: str, limit: int = 25) -> str:
    """Search MusicBrainz for recordings (tracks).

    Query syntax examples:
      'recording:"One More Time" AND artist:"Daft Punk"'
      'isrc:GBDUW0000053'

    Args:
        query: MusicBrainz query string.
        limit: Maximum number of results (1-100).
    """
    result = await musicbrainz.search_recordings(query, limit)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def musicbrainz_search_releases(query: str, limit: int = 25) -> str:
    """Search MusicBrainz for releases (albums).

    Args:
        query: MusicBrainz query string.
        limit: Maximum number of results (1-100).
    """
    result = await musicbrainz.search_releases(query, limit)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def musicbrainz_search_artists(query: str, limit: int = 25) -> str:
    """Search MusicBrainz for artists.

    Args:
        query: MusicBrainz query string.
        limit: Maximum number of results (1-100).
    """
    result = await musicbrainz.search_artists(query, limit)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def musicbrainz_recording_info(mbid: str) -> str:
    """Get a MusicBrainz recording by MBID, with artists, releases and ISRCs.

    Args:
        mbid: MusicBrainz recording ID (UUID).
    """
    result = await musicbrainz.get_recording(
        mbid, inc=["artists", "releases", "isrcs", "artist-credits"]
    )
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def musicbrainz_release_info(mbid: str) -> str:
    """Get a MusicBrainz release by MBID, with label, barcode, tracklist.

    Args:
        mbid: MusicBrainz release ID (UUID).
    """
    result = await musicbrainz.get_release(
        mbid, inc=["artists", "labels", "recordings"]
    )
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def musicbrainz_artist_info(mbid: str) -> str:
    """Get a MusicBrainz artist by MBID.

    Args:
        mbid: MusicBrainz artist ID (UUID).
    """
    result = await musicbrainz.get_artist(mbid, inc=["aliases", "tags"])
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def musicbrainz_lookup_isrc(isrc: str) -> str:
    """Find MusicBrainz recordings by ISRC code.

    ISRC is the international standard recording code — useful for
    cross-referencing Deezer/Spotify tracks with MusicBrainz data.

    Args:
        isrc: ISRC code (e.g. "GBDUW0000053").
    """
    result = await musicbrainz.get_release_by_isrc(isrc)
    return json.dumps(result, indent=2, default=str)


# --- Cover Art Archive tools (no auth required) ---


@mcp.tool()
async def coverart_get(release_mbid: str) -> str:
    """Get all cover art images for a MusicBrainz release.

    Args:
        release_mbid: MusicBrainz release MBID (UUID).
    """
    result = await coverart.get_cover_art(release_mbid)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def coverart_front_url(release_mbid: str, size: int = 500) -> str:
    """Get the front cover image URL for a MusicBrainz release.

    Args:
        release_mbid: MusicBrainz release MBID (UUID).
        size: Image size in pixels (250 or 500).
    """
    url = await coverart.get_cover_art_front(release_mbid, size)
    return json.dumps({"url": url}, indent=2)


# --- iTunes Search API tools (no auth required) ---


@mcp.tool()
async def itunes_search_tracks(query: str, limit: int = 25, country: str = "US") -> str:
    """Search iTunes for tracks. Returns previews, prices, genres.

    Args:
        query: Search query string.
        limit: Maximum number of results (1-200).
        country: ISO country code (e.g. "US", "FR", "GB").
    """
    result = await itunes.search_tracks(query, limit, country)
    return json.dumps([t.model_dump() for t in result], indent=2, default=str)


@mcp.tool()
async def itunes_search_albums(query: str, limit: int = 25, country: str = "US") -> str:
    """Search iTunes for albums.

    Args:
        query: Search query string.
        limit: Maximum number of results (1-200).
        country: ISO country code (e.g. "US", "FR", "GB").
    """
    result = await itunes.search_albums(query, limit, country)
    return json.dumps([a.model_dump() for a in result], indent=2, default=str)


@mcp.tool()
async def itunes_search_artists(
    query: str, limit: int = 25, country: str = "US"
) -> str:
    """Search iTunes for artists.

    Args:
        query: Search query string.
        limit: Maximum number of results (1-200).
        country: ISO country code (e.g. "US", "FR", "GB").
    """
    result = await itunes.search_artists(query, limit, country)
    return json.dumps([a.model_dump() for a in result], indent=2, default=str)


@mcp.tool()
async def itunes_album_tracks(album_id: int, country: str = "US") -> str:
    """Get all tracks from an iTunes album.

    Args:
        album_id: iTunes album (collection) ID.
        country: ISO country code (e.g. "US", "FR", "GB").
    """
    result = await itunes.get_album_tracks(album_id, country)
    return json.dumps([t.model_dump() for t in result], indent=2, default=str)


@mcp.tool()
async def itunes_artist_albums(
    artist_id: int, limit: int = 25, country: str = "US"
) -> str:
    """Get all albums from an iTunes artist.

    Args:
        artist_id: iTunes artist ID.
        limit: Maximum number of albums.
        country: ISO country code (e.g. "US", "FR", "GB").
    """
    result = await itunes.get_artist_albums(artist_id, limit, country)
    return json.dumps([a.model_dump() for a in result], indent=2, default=str)


# --- ListenBrainz tools (free, open source — MetaBrainz Foundation) ---


@mcp.tool()
async def listenbrainz_user_stats(username: str) -> str:
    """Get listening stats for a ListenBrainz user: total listens, top artists, top tracks.

    Args:
        username: ListenBrainz username.
    """
    result = await listenbrainz.get_user_stats(username)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def listenbrainz_user_top_artists(
    username: str, limit: int = 10, time_range: str = "all_time"
) -> str:
    """Get a ListenBrainz user's top artists.

    Args:
        username: ListenBrainz username.
        limit: Maximum number of artists (max 100).
        time_range: "this_week", "this_month", "this_year", "all_time".
    """
    result = await listenbrainz.get_user_top_artists(username, limit, time_range)
    return json.dumps([a.model_dump() for a in result], indent=2, default=str)


@mcp.tool()
async def listenbrainz_user_top_tracks(
    username: str, limit: int = 10, time_range: str = "all_time"
) -> str:
    """Get a ListenBrainz user's top tracks.

    Args:
        username: ListenBrainz username.
        limit: Maximum number of tracks (max 100).
        time_range: "this_week", "this_month", "this_year", "all_time".
    """
    result = await listenbrainz.get_user_top_tracks(username, limit, time_range)
    return json.dumps([r.model_dump() for r in result], indent=2, default=str)


@mcp.tool()
async def listenbrainz_user_playing_now(username: str) -> str:
    """Get what a ListenBrainz user is currently listening to.

    Args:
        username: ListenBrainz username.
    """
    result = await listenbrainz.get_user_listening_now(username)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def listenbrainz_user_recent_listens(username: str, limit: int = 10) -> str:
    """Get a ListenBrainz user's recent listening history.

    Args:
        username: ListenBrainz username.
        limit: Maximum number of listens (max 100).
    """
    result = await listenbrainz.get_user_recent_listens(username, limit)
    return json.dumps(result, indent=2, default=str)


@mcp.tool()
async def listenbrainz_sitewide_top_artists(
    limit: int = 10, time_range: str = "this_week"
) -> str:
    """Get the most listened artists across all of ListenBrainz.

    Args:
        limit: Maximum number of artists (max 100).
        time_range: "this_week", "this_month", "this_year", "all_time".
    """
    result = await listenbrainz.get_sitewide_top_artists(limit, time_range)
    return json.dumps([a.model_dump() for a in result], indent=2, default=str)


@mcp.tool()
async def listenbrainz_sitewide_top_tracks(
    limit: int = 10, time_range: str = "this_week"
) -> str:
    """Get the most listened tracks across all of ListenBrainz.

    Args:
        limit: Maximum number of tracks (max 100).
        time_range: "this_week", "this_month", "this_year", "all_time".
    """
    result = await listenbrainz.get_sitewide_top_tracks(limit, time_range)
    return json.dumps([r.model_dump() for r in result], indent=2, default=str)


@mcp.tool()
async def listenbrainz_metadata_lookup(recording_name: str, artist_name: str) -> str:
    """Look up MusicBrainz metadata (MBIDs, tags) for a recording on ListenBrainz.

    Args:
        recording_name: Name of the recording/track.
        artist_name: Name of the artist.
    """
    result = await listenbrainz.get_metadata_for_recording(recording_name, artist_name)
    return json.dumps([m.model_dump() for m in result], indent=2, default=str)


@mcp.tool()
async def listenbrainz_search_recordings(query: str, limit: int = 10) -> str:
    """Search for recordings using ListenBrainz Labs fuzzy search (MusicBrainz data).

    Args:
        query: Search query (e.g. "Daft Punk One More Time").
        limit: Maximum number of results.
    """
    result = await listenbrainz.search_recordings(query, limit)
    return json.dumps(result, indent=2, default=str)


# --- Genius tools (free, optional auth for higher rate limits) ---


@mcp.tool()
async def genius_search_songs(query: str, limit: int = 10) -> str:
    """Search Genius for songs. Returns lyrics URLs, annotations count, artist info.

    Args:
        query: Search query (e.g. "Daft Punk One More Time").
        limit: Maximum number of results (max 20).
    """
    result = await genius.search_songs(query, limit)
    return json.dumps([s.model_dump() for s in result], indent=2, default=str)


@mcp.tool()
async def genius_song_info(song_id: int) -> str:
    """Get detailed Genius song info: title, artist, album, release date, lyrics state.

    Args:
        song_id: Genius song ID.
    """
    result = await genius.get_song(song_id)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def genius_song_annotations(song_id: int) -> str:
    """Get annotations (explanations) for a Genius song.

    Args:
        song_id: Genius song ID.
    """
    result = await genius.get_song_annotations(song_id)
    return json.dumps([a.model_dump() for a in result], indent=2, default=str)


@mcp.tool()
async def genius_artist_info(artist_id: int) -> str:
    """Get Genius artist info: bio, social links, followers.

    Args:
        artist_id: Genius artist ID.
    """
    result = await genius.get_artist(artist_id)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def genius_artist_songs(
    artist_id: int, limit: int = 20, sort: str = "popularity"
) -> str:
    """Get songs by a Genius artist.

    Args:
        artist_id: Genius artist ID.
        limit: Maximum number of songs (max 50).
        sort: "popularity", "title", or "release_date".
    """
    result = await genius.get_artist_songs(artist_id, limit, sort)
    return json.dumps([s.model_dump() for s in result], indent=2, default=str)


# --- LRCLIB tools (free, no auth required) ---


@mcp.tool()
async def lrclib_search_lyrics(
    query: str,
    artist_name: str | None = None,
    album_name: str | None = None,
    limit: int = 10,
) -> str:
    """Search LRCLIB for synchronized (LRC) and plain-text lyrics.

    Args:
        query: Track name or search query.
        artist_name: Optional artist name filter.
        album_name: Optional album name filter.
        limit: Maximum number of results.
    """
    result = await lrclib.search_lyrics(query, artist_name, album_name, limit)
    return json.dumps([t.model_dump() for t in result], indent=2, default=str)


@mcp.tool()
async def lrclib_get_lyrics(
    track_name: str,
    artist_name: str,
    album_name: str | None = None,
    duration: int | None = None,
) -> str:
    """Get synchronized (LRC) and plain-text lyrics for a specific track.

    Args:
        track_name: Name of the track.
        artist_name: Name of the artist.
        album_name: Optional album name for better matching.
        duration: Optional track duration in seconds for better matching.
    """
    result = await lrclib.get_lyrics(track_name, artist_name, album_name, duration)
    if result is None:
        return json.dumps({"error": "Lyrics not found"}, indent=2)
    return json.dumps(result.model_dump(), indent=2, default=str)


# --- TheAudioDB tools (free API key required) ---


@mcp.tool()
async def theaudiodb_search_artists(query: str) -> str:
    """Search TheAudioDB for artists. Returns bio, genre, artwork, social links.

    Args:
        query: Artist name to search.
    """
    result = await theaudiodb.search_artists(query)
    return json.dumps([a.model_dump() for a in result], indent=2, default=str)


@mcp.tool()
async def theaudiodb_artist_info(artist_id: str) -> str:
    """Get detailed TheAudioDB artist info: bio, genre, country, artwork URLs.

    Args:
        artist_id: TheAudioDB artist ID.
    """
    result = await theaudiodb.get_artist(artist_id)
    if result is None:
        return json.dumps({"error": "Artist not found"}, indent=2)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def theaudiodb_artist_albums(artist_id: str) -> str:
    """Get all albums by a TheAudioDB artist.

    Args:
        artist_id: TheAudioDB artist ID.
    """
    result = await theaudiodb.get_artist_albums(artist_id)
    return json.dumps([a.model_dump() for a in result], indent=2, default=str)


@mcp.tool()
async def theaudiodb_search_albums(query: str, artist: str | None = None) -> str:
    """Search TheAudioDB for albums.

    Args:
        query: Album name to search.
        artist: Optional artist name filter.
    """
    result = await theaudiodb.search_albums(query, artist)
    return json.dumps([a.model_dump() for a in result], indent=2, default=str)


@mcp.tool()
async def theaudiodb_album_tracks(album_id: str) -> str:
    """Get all tracks from a TheAudioDB album.

    Args:
        album_id: TheAudioDB album ID.
    """
    result = await theaudiodb.get_album_tracks(album_id)
    return json.dumps([t.model_dump() for t in result], indent=2, default=str)


@mcp.tool()
async def theaudiodb_search_tracks(query: str, artist: str | None = None) -> str:
    """Search TheAudioDB for tracks. Returns duration, music video URLs.

    Args:
        query: Track name to search.
        artist: Optional artist name filter.
    """
    result = await theaudiodb.search_tracks(query, artist)
    return json.dumps([t.model_dump() for t in result], indent=2, default=str)


# --- Cache management tools ---


@mcp.tool()
async def cache_stats() -> str:
    """Get cache statistics: total entries, size, breakdown by service."""
    c = cache.get_cache()
    stats = c.stats()
    return json.dumps(stats, indent=2, default=str)


@mcp.tool()
async def cache_clear(service: str | None = None) -> str:
    """Clear cache entries. Optionally filter by service name.

    Args:
        service: Optional service name (e.g. "deezer", "musicbrainz").
                 If not provided, clears ALL cache entries.
    """
    c = cache.get_cache()
    count = c.clear(service)
    msg = f"Cleared {count} entries"
    if service:
        msg += f" for service '{service}'"
    else:
        msg += " (all services)"
    return json.dumps({"message": msg, "deleted": count}, indent=2)


@mcp.tool()
async def cache_clear_expired() -> str:
    """Remove all expired cache entries."""
    c = cache.get_cache()
    count = c.clear_expired()
    return json.dumps(
        {"message": f"Removed {count} expired entries", "deleted": count}, indent=2
    )


def main() -> None:
    """Entry point for the groove-mcp server."""
    import asyncio

    asyncio.run(mcp.run_stdio_async())


if __name__ == "__main__":
    main()
