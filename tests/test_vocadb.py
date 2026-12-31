"""Tests for the VocaDB tools, on a recorded answer."""

from groove_mcp import cache
from groove_mcp.vocadb import search_artists, search_songs

from .conftest import load

API = "https://vocadb.net/api"


async def test_search_songs(api):
    api.add(f"{API}/songs", load("vocadb_songs"))

    songs = await search_songs("Miku", limit=3)

    assert songs
    first = songs[0]
    assert first.id
    assert first.name
    assert first.artist_string
    assert first.url == f"https://vocadb.net/S/{first.id}"
    assert first.picture.startswith("https://")
    assert {"service", "url"} == set(first.pvs[0])
    assert api.params()["query"] == "Miku"
    assert api.params()["maxResults"] == "3"
    # A part of the title is enough, and covers come after the original song.
    assert api.params()["nameMatchMode"] == "Auto"
    assert api.params()["sort"] == "RatingScore"


async def test_search_artists(api):
    api.add(
        f"{API}/artists",
        {"items": [{"id": 1, "name": "DECO*27", "artistType": "Producer"}]},
    )

    artists = await search_artists("DECO*27")

    assert artists[0].name == "DECO*27"
    assert artists[0].artist_type == "Producer"
    assert artists[0].url == "https://vocadb.net/Ar/1"
    assert api.params()["nameMatchMode"] == "Auto"
    assert api.params()["sort"] == "FollowerCount"


async def test_only_useful_fields_are_cached(api):
    api.add(f"{API}/songs", load("vocadb_songs"))

    await search_songs("Miku")

    row = cache.get_cache()._conn.execute("SELECT value FROM cache").fetchone()
    assert "artistString" in row[0]
    assert "createDate" not in row[0]
