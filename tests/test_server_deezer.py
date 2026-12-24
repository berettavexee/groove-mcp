"""Contract tests for the Deezer MCP tools."""

import json
from unittest.mock import AsyncMock, patch

from groove_mcp import server
from groove_mcp.deezer import DeezerAlbum, DeezerTrack


async def test_artist_top_preserves_legacy_array_contract():
    track = DeezerTrack(id=1, title="Song")
    top = AsyncMock(return_value=[track])

    with patch("groove_mcp.server.deezer.get_artist_top", new=top):
        raw = await server.deezer_artist_top(27, limit=5, index=2)

    payload = json.loads(raw)
    assert isinstance(payload, list)
    assert payload[0]["title"] == "Song"
    top.assert_awaited_once_with(27, 5, 2)


async def test_album_info_uses_normalized_track_count():
    album = DeezerAlbum(id=302127, title="Discovery", nb_tracks=14)

    with patch(
        "groove_mcp.server.deezer.get_album",
        new=AsyncMock(return_value=album),
    ):
        raw = await server.deezer_album_info(302127)

    payload = json.loads(raw)
    assert payload["track_count"] == 14
    assert payload["title"] == "Discovery"


async def test_artist_overview_tool_delegates_to_aggregator():
    expected = {"artist": {"id": 27}, "related": {"data": []}}
    overview = AsyncMock(return_value=expected)

    with patch("groove_mcp.server.deezer.get_artist_overview", new=overview):
        raw = await server.deezer_artist_overview(27, ["related"], 5, 2)

    assert json.loads(raw) == expected
    overview.assert_awaited_once_with(27, ["related"], 5, 2)


async def test_album_overview_tool_delegates_to_aggregator():
    expected = {"album": {"id": 302127}, "tracks": {"data": []}}
    overview = AsyncMock(return_value=expected)

    with patch("groove_mcp.server.deezer.get_album_overview", new=overview):
        raw = await server.deezer_album_overview(302127, ["tracks"], 25, 4)

    assert json.loads(raw) == expected
    overview.assert_awaited_once_with(302127, ["tracks"], 25, 4)


async def test_track_overview_tool_delegates_to_aggregator():
    expected = {"track": {"id": 3135553}, "artist": {"id": 27}}
    overview = AsyncMock(return_value=expected)

    with patch("groove_mcp.server.deezer.get_track_overview", new=overview):
        raw = await server.deezer_track_overview(3135553, ["artist"])

    assert json.loads(raw) == expected
    overview.assert_awaited_once_with(3135553, ["artist"])
