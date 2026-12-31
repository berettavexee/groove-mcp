"""Tests for the Internet Archive tools, on recorded API answers."""

import pytest

from groove_mcp import cache
from groove_mcp.archiveorg import get_item, search
from groove_mcp.errors import GrooveError, NotFoundError

from .conftest import load

API = "https://archive.org"
ITEM = "4Lh2024-09-13.AKGCK62.Flac24"


async def test_search_etree(api):
    api.add(f"{API}/advancedsearch.php", load("archiveorg_search"))

    result = await search('creator:"Grateful Dead"', limit=5)

    assert result["num_found"] > 0
    first = result["results"][0]
    assert first.identifier
    assert first.title
    assert first.artist == "Grateful Dead"
    params = api.params()
    assert params["output"] == "json"
    assert "collection:etree" in params["q"]
    assert "Grateful Dead" in params["q"]


async def test_get_item(api):
    api.add(f"{API}/metadata/{ITEM}", load("archiveorg_item"))

    item = await get_item(ITEM)

    assert item.identifier == ITEM
    assert item.date == "2024-09-13"
    assert item.venue.strip() == "Harvest Moon Festival"
    assert item.taper == "Rich Stoler"
    assert item.artist == "Four Lean Hounds"
    assert item.location == "Morrisville, PA"
    assert item.url == f"{API}/details/{ITEM}"
    assert item.files_count > 0


async def test_unknown_item(api):
    api.add(f"{API}/metadata/nope", status=404)

    with pytest.raises(NotFoundError):
        await get_item("nope")


async def test_an_unknown_item_is_not_cached(api):
    """archive.org answers with an empty document, and HTTP 200."""
    api.add(f"{API}/metadata/{ITEM}", {})
    api.add(f"{API}/metadata/{ITEM}", load("archiveorg_item"))

    with pytest.raises(NotFoundError, match="No archive.org item"):
        await get_item(ITEM)

    assert (await get_item(ITEM)).identifier == ITEM  # published since then


async def test_fields_with_several_values(api):
    metadata = {
        "identifier": "x",
        "creator": ["Bob Dylan", "The Band"],
        "collection": "etree",
    }
    api.add(f"{API}/metadata/x", {"metadata": metadata})

    item = await get_item("x")

    assert item.artist == "Bob Dylan; The Band"
    assert item.collection == ["etree"]


async def test_the_lifetime_of_an_item_depends_on_its_age(api):
    metadata = {"identifier": "x", "date": "1977-05-08"}
    api.add(f"{API}/metadata/x", {"metadata": metadata})

    await get_item("x")

    _, created, expires = cache.get_cache().lookup("archiveorg", "/metadata/x")
    assert expires - created == pytest.approx(30 * 86400)


async def test_a_refused_search_is_an_error_that_is_not_cached(api):
    """It comes with HTTP 200."""
    error = "a structure was opened but not closed (group open at position 1)"
    api.add(f"{API}/advancedsearch.php", {"error": error})

    with pytest.raises(GrooveError, match="opened but not closed"):
        await search('creator:"Grateful')

    assert cache.get_cache().stats()["total_entries"] == 0
