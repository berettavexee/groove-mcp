"""groove-mcp — MCP server for music metadata search.

Sources: Deezer, Last.fm, ListenBrainz, MusicBrainz, Cover Art Archive, iTunes.
"""

import json

from mcp.server.mcpserver import MCPServer

from . import coverart, deezer, itunes, lastfm, listenbrainz, musicbrainz

mcp = MCPServer("groove-mcp")


# --- Deezer tools (no auth required) ---


@mcp.tool()
async def deezer_search(query: str, entity: str = "track", limit: int = 25) -> str:
    """Search Deezer for tracks, albums, artists, or playlists.

    Args:
        query: Search query string.
        entity: One of "track", "album", "artist", "playlist".
        limit: Maximum number of results (1-100).
    """
    result = await deezer.search(query, entity, min(limit, 100))
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def deezer_track_info(track_id: int) -> str:
    """Get detailed Deezer track metadata: BPM, ISRC, duration, artist, album.

    Args:
        track_id: Deezer track ID.
    """
    result = await deezer.get_track(track_id)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def deezer_album_info(album_id: int) -> str:
    """Get detailed Deezer album metadata: tracklist, label, release date, covers, genres.

    Args:
        album_id: Deezer album ID.
    """
    result = await deezer.get_album(album_id)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def deezer_artist_info(artist_id: int) -> str:
    """Get Deezer artist metadata: name, picture, fan count, album count.

    Args:
        artist_id: Deezer artist ID.
    """
    result = await deezer.get_artist(artist_id)
    return json.dumps(result.model_dump(), indent=2, default=str)


@mcp.tool()
async def deezer_artist_top(artist_id: int, limit: int = 10) -> str:
    """Get an artist's top tracks on Deezer.

    Args:
        artist_id: Deezer artist ID.
        limit: Maximum number of tracks.
    """
    result = await deezer.get_artist_top(artist_id, limit)
    return json.dumps([t.model_dump() for t in result], indent=2, default=str)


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


def main() -> None:
    """Entry point for the groove-mcp server."""
    import asyncio

    asyncio.run(mcp.run_stdio_async())


if __name__ == "__main__":
    main()
