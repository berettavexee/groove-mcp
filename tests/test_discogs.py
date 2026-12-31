"""Tests for the Discogs tools, on responses recorded from the real API."""

import pytest

from groove_mcp import cache, discogs
from groove_mcp.config import settings
from groove_mcp.errors import ConfigurationError, NotFoundError

from .conftest import load

API = "https://api.discogs.com"


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setattr(settings, "discogs_token", "test-token")
    return "test-token"


async def test_search(token, api):
    api.add(f"{API}/database/search", load("discogs_search"))

    result = await discogs.search("Daft Punk Discovery", limit=10)

    assert result["total"] == 174
    first = result["results"][0]
    assert first.id == 2879
    assert first.title == "Daft Punk - Discovery"
    assert first.year == "2001"
    assert first.label == "Virgin"  # and not its publishers, listed next
    assert first.catno == "V2940"
    assert first.styles == ["Disco", "House", "Electro", "French House"]
    assert first.master_id == 26647
    assert first.cover_image
    params = api.params()
    assert params["q"] == "Daft Punk Discovery"
    assert params["type"] == "release"
    assert api.requests[0].headers["authorization"] == f"Discogs token={token}"


async def test_search_by_barcode(token, api):
    api.add(f"{API}/database/search", load("discogs_barcode"))

    result = await discogs.search(barcode="724384960612")

    assert result["results"][0].title == "Daft Punk - Discovery"
    assert api.params()["barcode"] == "724384960612"
    assert "q" not in api.params()


async def test_a_barcode_is_the_same_with_or_without_spaces(token, api):
    api.add(f"{API}/database/search", load("discogs_barcode"))

    spaced = await discogs.search(barcode="7 24384 96061 2")

    assert await discogs.search(barcode="724384960612") == spaced
    assert len(api.requests) == 1


@pytest.mark.parametrize("query", [None, " "])
async def test_search_requires_a_query_or_barcode(api, query):
    with pytest.raises(ValueError, match="Provide query or barcode"):
        await discogs.search(query)
    api.assert_not_called()


async def test_search_rejects_a_bad_type(api):
    with pytest.raises(ValueError, match="type must be one of"):
        await discogs.search("Discovery", type="song")
    api.assert_not_called()


async def test_release(token, api):
    api.add(f"{API}/releases/2879", load("discogs_release"))

    release = await discogs.get_release(2879)

    assert release.title == "Discovery"
    assert release.artists == ["Daft Punk"]
    assert [(label.name, label.catno) for label in release.labels] == [
        ("Virgin", "V2940"),
        ("Virgin", "8496061"),
        ("Virgin", "7243 8496061 2"),
    ]
    assert release.formats == ["Vinyl, LP, Album, Stereo"]
    assert len(release.tracklist) == 14
    assert release.tracklist[0].title == "One More Time"
    assert release.tracklist[0].type is None
    assert release.tracklist[0].credits["Vocals"] == ["Romanthony"]
    assert release.credits["Producer"] == ["Daft Punk"]
    assert release.front_image  # the primary image
    assert release.front_image not in release.images
    assert len(release.images) == discogs.MAX_IMAGES  # of the 16 other ones
    assert release.barcode == ["724384960612"]  # spaces stripped, deduplicated
    assert release.master_id
    api.assert_called_once_with(f"{API}/releases/2879")


async def test_the_tracks_of_a_compilation_have_their_own_artists(token, api):
    api.add(f"{API}/releases/763070", load("discogs_compilation"))

    release = await discogs.get_release(763070)

    assert release.artists == ["Various"]
    assert release.tracklist[0].title == "You Can't Hurry Love"
    assert release.tracklist[0].artists == ["Phil Collins"]
    assert [label.name for label in release.labels] == ["EMI", "Virgin"]


async def test_headings_and_works_in_several_parts(token, api):
    api.add(f"{API}/releases/5696285", load("discogs_classical"))

    tracks = (await discogs.get_release(5696285)).tracklist

    assert tracks[0].type == "heading"
    assert tracks[1].type is None
    symphony = tracks[-1]
    assert (symphony.type, symphony.title) == (
        "index",
        "Symphony No. 5 In C Minor, Op. 67",
    )
    assert [t.position for t in symphony.sub_tracks] == ["5", "6", "7", "8"]
    assert symphony.sub_tracks[0].title == "I. Allegro Con Brio"


async def test_an_unknown_year_is_left_out(token, api):
    """Discogs says 0."""
    api.add(f"{API}/releases/10495718", load("discogs_no_year"))

    release = await discogs.get_release(10495718)

    assert release.year is None
    assert release.front_image is None  # the only image is not the cover
    assert len(release.images) == 1


async def test_a_credit_may_be_limited_to_some_tracks(token, api):
    api.add(f"{API}/releases/1112902", load("discogs_limited_credits"))

    release = await discogs.get_release(1112902)

    assert (
        "Rade Milivojević (A1 to A3, B2, B3, C2 to D2)" in release.credits["Producer"]
    )


async def test_master(token, api):
    api.add(f"{API}/masters/26647", load("discogs_master"))

    master = await discogs.get_master(26647)

    assert master.title == "Discovery"
    assert master.artists == ["Daft Punk"]
    assert master.year == 2001
    assert master.main_release == 2879
    assert master.tracklist[0].title == "One More Time"
    assert master.front_image


async def test_an_unknown_entry_is_reported(token, api):
    api.add(f"{API}/masters/1", {"message": "Master Release not found."}, status=404)

    with pytest.raises(NotFoundError, match="No Discogs master 1"):
        await discogs.get_master(1)


async def test_the_lifetime_is_the_one_of_the_service(token, api, monkeypatch):
    monkeypatch.setitem(cache.DEFAULT_TTLS, "discogs", 60)
    api.add(f"{API}/releases/2879", load("discogs_release"))

    await discogs.get_release(2879)

    _, created, expires = cache.get_cache().lookup("discogs", "/releases/2879")
    assert expires - created == pytest.approx(60)


async def test_artist(token, api):
    api.add(f"{API}/artists/1289", load("discogs_artist"))

    artist = await discogs.get_artist(1289)

    assert artist.name == "Daft Punk"
    assert artist.members == ["Thomas Bangalter", "Guy-Manuel de Homem-Christo"]
    assert len(artist.images) == discogs.MAX_IMAGES  # of 29
    assert len(artist.aliases) == 1
    assert len(artist.urls) == 18


async def test_without_a_token_the_module_refuses(api):
    with pytest.raises(ConfigurationError, match="DISCOGS_TOKEN"):
        await discogs.get_release(2879)
    api.assert_not_called()
