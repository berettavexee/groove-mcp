"""Tests for what an MCP client sees: tools, output format and errors."""

import json
import os
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.mcpserver.exceptions import ToolError

from groove_mcp import server
from groove_mcp.cache import get_cache
from groove_mcp.config import settings
from groove_mcp.registry import REGISTRY, build_server

from .conftest import load

DEEZER = "https://api.deezer.com"


async def tools(app=None):
    app = app or build_server(settings, {})
    return {tool.name: tool for tool in await app.list_tools()}


async def call(name, **arguments):
    result = await build_server(settings, {}).call_tool(name, arguments)
    return [block.text for block in result.content]


async def test_services_without_their_key_are_hidden():
    groups = {name.partition("_")[0] for name in await tools()}

    assert {"music", "deezer", "musicbrainz", "wikipedia", "cache"} <= groups
    assert not groups & {"genius", "lastfm", "fanarttv", "discogs"}


async def test_a_key_reveals_its_service(monkeypatch):
    monkeypatch.setattr(settings, "genius_access_token", "tok")

    assert "genius_search_songs" in await tools()


@pytest.mark.parametrize(
    ("value", "expected"),
    [("music, Deezer", {"music", "deezer"}), ("deezer,typo", {"deezer"})],
)
async def test_services_can_be_selected(monkeypatch, value, expected):
    monkeypatch.setattr(settings, "groove_services", value)

    assert {name.partition("_")[0] for name in await tools()} == expected


async def test_a_wrong_selection_does_not_leave_the_server_empty(monkeypatch):
    monkeypatch.setattr(settings, "groove_services", "typo")

    assert "music_track_lookup" in await tools()


async def test_instructions_only_mention_the_exposed_tools(monkeypatch):
    everything = build_server(settings, server.INSTRUCTIONS).instructions
    monkeypatch.setattr(settings, "groove_services", "music")
    light = build_server(settings, server.INSTRUCTIONS).instructions

    assert "music_playlist_build" in light
    assert "deezer_" in everything
    assert "deezer_" not in light


async def test_every_tool_is_documented_and_annotated():
    writing, destructive = set(), set()
    for name, tool in (await tools()).items():
        assert tool.description, name
        for argument in tool.input_schema["properties"]:
            assert f"{argument}:" in tool.description, f"{name}: {argument}"
        assert tool.output_schema is None, name
        if not tool.annotations.read_only_hint:
            writing.add(name)
        if tool.annotations.destructive_hint:
            destructive.add(name)
    assert destructive == {"cache_clear", "cache_clear_expired"}
    assert writing - destructive == {"music_playlist_build"}
    assert len({spec.name for spec in REGISTRY}) == len(REGISTRY)


async def test_output_is_compact_and_keeps_accents(api):
    api.add(f"{DEEZER}/artist/1", {"id": 1, "name": "Beyoncé", "picture": "x"})

    assert await call("deezer_artist_info", artist_id=1) == [
        '{"id":1,"name":"Beyoncé","radio":false}'
    ]


async def test_deezer_output_can_be_raw(api, monkeypatch):
    monkeypatch.setattr(settings, "deezer_raw_output", True)
    raw = {"data": [{"id": 1, "picture": "x"}], "checksum": "abc"}
    api.add(f"{DEEZER}/artist/27/related", raw)

    (text,) = await call("deezer_artist_related", artist_id=27)

    assert json.loads(text) == raw


async def test_every_deezer_list_is_short(api):
    page = {"data": [load("deezer_track")]}
    short = {
        "id": 3135553,
        "title": "One More Time",
        "duration": 320,
        "artist": {"id": 27, "name": "Daft Punk"},
        "album": {"id": 302127, "title": "Discovery"},
    }
    api.add(f"{DEEZER}/artist/27/top", page)
    api.add(f"{DEEZER}/artist/27/radio", page)
    api.add(f"{DEEZER}/search/track", page)

    (top,) = await call("deezer_artist_top", artist_id=27)
    (radio,) = await call("deezer_artist_radio", artist_id=27)
    (search,) = await call("deezer_search", query="x")

    for item in (
        json.loads(top)[0],
        json.loads(radio)["data"][0],
        json.loads(search)["data"][0],
    ):
        assert short.items() <= item.items()
        assert "link" not in item
        assert "http" not in json.dumps(item)


async def test_deezer_get_is_never_trimmed(api):
    raw = load("deezer_track")
    api.add(f"{DEEZER}/track/3135553", raw)

    (text,) = await call("deezer_get", path="/track/3135553")

    assert json.loads(text) == raw


async def test_album_overview_does_not_repeat_the_tracklist(api):
    tracks = {"data": [{"id": 1, "title": "Song"}]}
    api.add(f"{DEEZER}/album/1", {"id": 1, "title": "Album", "tracks": tracks})
    api.add(f"{DEEZER}/album/1/tracks", tracks)

    (text,) = await call("deezer_album_overview", album_id=1)

    assert json.loads(text)["tracks"] == tracks
    assert "tracks" not in json.loads(text)["album"]


@pytest.mark.parametrize(
    ("name", "arguments", "message"),
    [
        ("deezer_search", {"query": "x", "entity": "bad"}, "entity must be one of"),
        ("deezer_get", {"path": "/user/me"}, "non-public Deezer path"),
        ("musicbrainz_artist_info", {"mbid": "x"}, "Invalid MusicBrainz ID"),
        ("coverart_get", {}, "release_mbid or release_group_mbid"),
        ("lrclib_get_lyrics", {}, "track_name and artist_name"),
    ],
)
async def test_errors_reach_the_client(api, name, arguments, message):
    with pytest.raises(ToolError, match=message):
        await call(name, **arguments)
    api.assert_not_called()


async def test_upstream_errors_reach_the_client(api):
    api.add("https://lrclib.net/api/get", status=404)

    with pytest.raises(ToolError, match="Lyrics not found"):
        await call("lrclib_get_lyrics", track_name="x", artist_name="y")


async def test_format_changes_are_reported_as_such(api):
    api.add("https://itunes.apple.com/search", {"unexpected": True})

    with pytest.raises(ToolError, match="unexpected format"):
        await call("itunes_search_tracks", query="x")


async def test_outdated_data_comes_with_a_warning(api):
    get_cache().set("deezer", "/artist/27", {"id": 27, "name": "Daft Punk"}, ttl=-10)
    api.add(f"{DEEZER}/artist/27", status=503)

    data, warning = await call("deezer_artist_info", artist_id=27)

    assert json.loads(data)["name"] == "Daft Punk"
    assert warning.startswith("Warning: Deezer is unavailable")


async def test_lyrics_search_is_light_by_default(api):
    api.add("https://lrclib.net/api/search", load("lrclib_search"))

    (text,) = await call("lrclib_search_lyrics", query="One More Time")
    (full,) = await call(
        "lrclib_search_lyrics", query="One More Time", include_lyrics=True
    )

    assert "plain_lyrics" not in json.loads(text)[0]
    assert json.loads(text)[0]["has_plain_lyrics"] is True
    assert json.loads(full)[0]["plain_lyrics"] == "(lyrics)"


async def test_lyrics_format(api):
    api.add("https://lrclib.net/api/get/1", load("lrclib_get"))

    (text,) = await call("lrclib_get_lyrics", lyrics_id=1, format="plain")

    assert "plain_lyrics" in text
    assert "synced_lyrics" not in text


async def test_cache_tools(api):
    get_cache().set("deezer", "/x", {"a": 1})

    assert json.loads((await call("cache_stats"))[0])["by_service"] == {"deezer": 1}
    assert json.loads((await call("cache_clear", service="deezer"))[0]) == {
        "deleted": 1,
        "service": "deezer",
    }


async def test_over_stdio(tmp_path):
    """The real server, started as an MCP client does."""
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "groove_mcp.server"],
        cwd=tmp_path,
        env={**os.environ, "CACHE_DB_PATH": str(tmp_path / "stdio.db")},
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as s:
        await s.initialize()
        names = {tool.name for tool in (await s.list_tools()).tools}
        result = await s.call_tool("cache_stats", {})

    assert "music_track_lookup" in names
    assert json.loads(result.content[0].text)["db_path"].endswith("stdio.db")


def test_the_module_server_is_built():
    assert server.mcp.name == "groove-mcp"
