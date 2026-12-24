"""Tests for Last.fm metadata tools.

These payloads follow the documentation: API keys are now a paid feature.
"""

import pytest

from groove_mcp.config import settings
from groove_mcp.errors import ConfigurationError, GrooveError
from groove_mcp.lastfm import get_album_info, get_artist_info, get_track_info

API = "https://ws.audioscrobbler.com/2.0"


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(settings, "lastfm_api_key", "test_api_key")


async def test_get_track_info(api, key):
    track = {
        "name": "Harder, Better, Faster, Stronger",
        "listeners": "50000",
        "artist": {"name": "Daft Punk"},
        "toptags": {"tag": [{"name": "electronic"}]},
    }
    api.add(API, {"track": track})

    result = await get_track_info("Daft Punk", "Harder, Better, Faster, Stronger")

    assert result.name == "Harder, Better, Faster, Stronger"
    assert result.listeners == 50000
    assert api.params()["api_key"] == "test_api_key"


async def test_artist_stats_are_nested(api, key):
    stats = {"listeners": "2000000", "playcount": "50000000"}
    api.add(API, {"artist": {"name": "Daft Punk", "stats": stats}})

    artist = await get_artist_info("Daft Punk")

    assert artist.listeners == 2000000
    assert artist.playcount == 50000000


async def test_empty_objects_are_empty_strings(api, key):
    api.add(API, {"album": {"name": "Discovery", "tags": "", "wiki": ""}})

    assert (await get_album_info("Daft Punk", "Discovery")).tags is None


async def test_api_errors(api, key):
    api.add(API, {"error": 6, "message": "Artist not found"})

    with pytest.raises(GrooveError, match="Artist not found"):
        await get_artist_info("x")


async def test_missing_api_key(api):
    with pytest.raises(ConfigurationError, match="LASTFM_API_KEY"):
        await get_track_info("Artist", "Track")
    api.assert_not_called()
