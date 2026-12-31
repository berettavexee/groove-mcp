"""Tests for the Apple Music RSS chart tools, on recorded feeds."""

import pytest

from groove_mcp import cache
from groove_mcp.apple import chart_albums, chart_songs
from groove_mcp.errors import UpstreamUnavailableError

from .conftest import load

API = "https://rss.marketingtools.apple.com/api/v2"


async def test_chart_songs(api):
    api.add(f"{API}/fr/music/most-played/100/songs.json", load("apple_chart_songs"))

    chart = await chart_songs("FR", limit=5)

    assert chart["country"].lower() == "fr"
    assert chart["kind"] == "songs"
    first = chart["entries"][0]
    assert first.artist_name and first.name
    assert first.genres  # ["Hip-hop/Rap", "Musique"]
    assert first.url.startswith("https://music.apple.com/")
    api.assert_called_once_with(f"{API}/fr/music/most-played/100/songs.json")


async def test_chart_albums(api):
    api.add(f"{API}/us/music/most-played/100/albums.json", load("apple_chart_albums"))

    chart = await chart_albums("us", limit=3)

    assert chart["kind"] == "albums"
    assert chart["entries"][0].name
    assert chart["entries"][0].artwork


async def test_a_chart_is_cached_whatever_the_limit(api):
    api.add(f"{API}/fr/music/most-played/100/songs.json", load("apple_chart_songs"))

    short = await chart_songs("fr", limit=2)
    long = await chart_songs("fr", limit=500)  # Apple refuses more than 100

    assert len(api.requests) == 1
    assert len(short["entries"]) == 2
    assert long["entries"][:2] == short["entries"]


async def test_an_answer_without_a_feed_is_not_cached(api):
    api.add(f"{API}/fr/music/most-played/100/songs.json", {})

    with pytest.raises(UpstreamUnavailableError):
        await chart_songs("fr")

    assert cache.get_cache().stats()["total_entries"] == 0
