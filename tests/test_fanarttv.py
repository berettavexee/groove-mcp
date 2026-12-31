"""Tests for the Fanart.tv tools, on a response shaped like the documented one."""

import pytest

from groove_mcp import cache, fanarttv
from groove_mcp.config import settings
from groove_mcp.errors import ConfigurationError, NotFoundError

from .conftest import load

API = "https://webservice.fanart.tv/v3"
ARTIST = "056e4f3e-d505-4dad-8ec1-d04f521cbb56"  # Daft Punk
RELEASE_GROUP = "48117b90-a16e-34ca-a514-19c702df1158"  # Discovery


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(settings, "fanarttv_api_key", "test-key")
    return "test-key"


async def test_artist(key, api):
    api.add(
        f"{API}/music/{ARTIST}", load("fanarttv_artist")
    )  # recorded from the real API

    art = await fanarttv.get_artist(ARTIST)

    assert art.mbid == ARTIST
    assert art.name == "Daft Punk"
    assert len(art.thumbs) == 5  # the fixture keeps the first ones
    assert art.thumbs[0].url.startswith("https://assets.fanart.tv/")
    assert isinstance(art.thumbs[0].likes, int)  # string in the API, int here
    assert art.backgrounds and art.logos_hd and art.banner
    assert api.requests[0].headers["api-key"] == key
    api.assert_called_once_with(f"{API}/music/{ARTIST}")


async def test_albums(key, api):
    api.add(
        f"{API}/music/albums/{RELEASE_GROUP}", load("fanarttv_albums")
    )  # real recording

    art = await fanarttv.get_album(RELEASE_GROUP)

    assert art.mbid == RELEASE_GROUP
    assert art.artist == "Daft Punk"  # the endpoint answers with the artist's name
    covers = art.releases[RELEASE_GROUP]["albumcover"]
    assert covers[0].url.startswith("https://assets.fanart.tv/")
    assert art.releases[RELEASE_GROUP]["cdart"]


@pytest.mark.parametrize(
    ("path", "get"),
    [("music", fanarttv.get_artist), ("music/albums", fanarttv.get_album)],
)
async def test_no_artwork_is_not_found_and_not_cached(key, api, path, get):
    """The real API answers with an empty document, and HTTP 200."""
    api.add(f"{API}/{path}/{ARTIST}", {})

    with pytest.raises(NotFoundError, match="No Fanart.tv artwork"):
        await get(ARTIST)

    assert cache.get_cache().stats()["total_entries"] == 0


async def test_without_a_key_the_module_refuses(api):
    with pytest.raises(ConfigurationError, match="FANARTTV_API_KEY"):
        await fanarttv.get_artist(ARTIST)
    api.assert_not_called()


async def test_an_invalid_mbid_is_rejected(api):
    with pytest.raises(ValueError, match="Invalid MusicBrainz ID"):
        await fanarttv.get_artist("nope")
    api.assert_not_called()
