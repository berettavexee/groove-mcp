"""groove-mcp — MCP server for music metadata search (Deezer & Last.fm)."""

import json

from mcp.server.mcpserver import MCPServer

from . import deezer, lastfm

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


def main() -> None:
    """Entry point for the groove-mcp server."""
    import asyncio

    asyncio.run(mcp.run_stdio_async())


if __name__ == "__main__":
    main()
