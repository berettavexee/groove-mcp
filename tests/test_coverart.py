"""Tests for Cover Art Archive tools, on recorded responses."""

import pytest

from groove_mcp.coverart import (
    front_cover_url,
    get_cover_art,
    get_cover_art_by_release_group,
)
from groove_mcp.errors import NotFoundError

from .conftest import load

MBID = "76df3287-6cda-33eb-8e9a-044b5e15ffdd"
BASE = "https://coverartarchive.org"


async def test_get_cover_art_follows_the_redirect(api):
    target = "https://archive.org/download/index.json"
    api.add(f"{BASE}/release/{MBID}", status=307, headers={"Location": target})
    api.add(target, load("coverart_release"))

    result = await get_cover_art(MBID)

    front = result.images[0]
    assert front.front is True
    assert front.types == ["Front"]
    assert front.image.startswith("https://")
    assert set(front.thumbnails) == {"250", "500", "1200"}
    assert all(url.startswith("https://") for url in front.thumbnails.values())


async def test_get_cover_art_by_release_group(api):
    api.add(f"{BASE}/release-group/{MBID}", load("coverart_release"))

    assert (await get_cover_art_by_release_group(MBID)).images


async def test_missing_cover_art(api):
    api.add(f"{BASE}/release/{MBID}", content=b"<html>", status=404)

    with pytest.raises(NotFoundError, match="No cover art"):
        await get_cover_art(MBID)


@pytest.mark.parametrize(
    ("size", "expected"),
    [(100, 250), (250, 250), (500, 500), (1000, 500), (1200, 1200)],
)
def test_front_cover_url(size, expected):
    assert front_cover_url(MBID, size) == f"{BASE}/release/{MBID}/front-{expected}"
