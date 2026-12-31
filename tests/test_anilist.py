"""Tests for the AniList GraphQL tools, on recorded answers."""

import pytest

from groove_mcp.anilist import get_media, search
from groove_mcp.config import settings
from groove_mcp.errors import GrooveError

from .conftest import load

API = "https://graphql.anilist.co"


async def test_search(api):
    api.add(API, load("anilist_search"))

    results = await search("Naruto")

    assert results[0].id == 20
    assert results[0].title.romaji == "NARUTO"
    assert results[0].episodes == 220
    assert "Action" in results[0].genres
    assert len(api.requests) == 1
    assert api.requests[0].method == "POST"


async def test_search_rejects_a_bad_type(api):
    with pytest.raises(ValueError, match="Invalid media type"):
        await search("Naruto", "FILM")
    api.assert_not_called()


async def test_media(api):
    api.add(API, load("anilist_media"))

    media = await get_media(20)

    assert media.title.romaji == "NARUTO"
    assert "Studio Pierrot" in media.studios
    relations = {r.relation for r in media.relations}
    assert "SEQUEL" in relations
    assert any("Shippuuden" in (r.title or "") for r in media.relations)


async def test_graphql_error_is_reported(api):
    api.add(API, {"errors": [{"message": 'Cannot query field "x"'}], "data": None})

    with pytest.raises(GrooveError, match="Cannot query field"):
        await get_media(20)


def _page(*titles: str) -> dict:
    media = [{"id": i, "title": {"romaji": t}} for i, t in enumerate(titles, 1)]
    return {"data": {"Page": {"media": media}}}


async def test_each_search_has_its_own_cache_entry(api):
    api.add(API, _page("NARUTO"))
    api.add(API, _page("BLEACH"))

    naruto = await search("Naruto")
    bleach = await search("Bleach")

    assert [m.title.romaji for m in naruto + bleach] == ["NARUTO", "BLEACH"]
    assert await search("Naruto") == naruto
    assert len(api.requests) == 2  # the last search came from the cache


async def test_each_media_has_its_own_cache_entry(api):
    for media_id in (20, 1):
        api.add(API, {"data": {"Media": {"id": media_id}}})

    assert (await get_media(20)).id == 20
    assert (await get_media(1)).id == 1


async def test_the_cache_can_be_disabled(api, monkeypatch):
    monkeypatch.setattr(settings, "cache_enabled", False)
    api.add(API, _page("NARUTO"))

    await search("Naruto")
    await search("Naruto")

    assert len(api.requests) == 2


async def test_graphql_errors_are_not_cached(api):
    api.add(API, {"errors": [{"message": "Internal error"}], "data": None})
    api.add(API, load("anilist_media"))

    with pytest.raises(GrooveError, match="Internal error"):
        await get_media(20)

    assert (await get_media(20)).title.romaji == "NARUTO"


async def test_requests_stay_under_the_quota(api):
    """AniList announces 30 requests per minute."""
    api.add(API, _page("NARUTO"))

    for i in range(31):
        await search(f"Naruto {i}")

    assert max(api.sleeps) > 60  # sleeps are not real here, so they add up
