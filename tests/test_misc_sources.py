"""Tests for IMSLP, Radio Browser, MusicBrainz ratings and ListenBrainz similar recordings."""

import pytest

from groove_mcp import cache, imslp, listenbrainz, musicbrainz, radiobrowser
from groove_mcp.errors import GrooveError

from .conftest import load

MBID = "60fa767a-d85d-4991-82bc-4294e0b11ae7"  # One More Time


async def test_imslp_search(api):
    api.add("https://imslp.org/api.php", load("imslp_search"))

    results = await imslp.search("Chopin Nocturne", limit=5)

    assert results
    assert "Nocturne" in results[0].title
    assert "searchmatch" not in (results[0].snippet or "")  # HTML stripped
    assert results[0].url.startswith("https://imslp.org/wiki/")
    params = api.params()
    assert params["action"] == "query"
    assert params["srsearch"] == "Chopin Nocturne"
    assert params["srnamespace"] == "0"


async def test_imslp_composers_are_categories(api):
    api.add("https://imslp.org/api.php", load("imslp_composers"))

    results = await imslp.search("Frédéric Chopin", "composer")

    assert api.params()["srnamespace"] == "14"
    assert results[0].title == "Chopin, Frédéric"
    assert results[0].url.startswith("https://imslp.org/wiki/Category%3AChopin")


async def test_imslp_rejects_a_bad_kind(api):
    with pytest.raises(ValueError, match="kind must be one of"):
        await imslp.search("Chopin", "score")
    api.assert_not_called()


async def test_imslp_errors_are_not_cached(api):
    """MediaWiki returns them with HTTP 200."""
    error = {"code": "ratelimited", "info": "You've exceeded your rate limit."}
    api.add("https://imslp.org/api.php", {"error": error})
    api.add("https://imslp.org/api.php", load("imslp_search"))

    with pytest.raises(GrooveError, match="exceeded your rate limit"):
        await imslp.search("Chopin Nocturne")

    assert await imslp.search("Chopin Nocturne")


async def test_radiobrowser_search(api):
    api.add(
        "https://de1.api.radio-browser.info/json/stations/search",
        load("radiobrowser_stations"),
    )

    stations = await radiobrowser.search_stations(tag="jazz", limit=3)

    assert stations
    first = stations[0]
    assert first.uuid and first.name
    assert "jazz" in first.tags
    assert first.url
    assert api.params()["tag"] == "jazz"
    row = cache.get_cache()._conn.execute("SELECT value FROM cache").fetchone()
    assert "stationuuid" in row[0]
    assert "clickcount" not in row[0]  # of no use, so not cached


async def test_musicbrainz_ratings(api):
    api.add(
        f"https://musicbrainz.org/ws/2/recording/{MBID}",
        load("musicbrainz_recording_ratings"),
    )

    result = await musicbrainz.get_ratings("recording", MBID)

    assert result["mbid"] == MBID
    assert result["rating"] == pytest.approx(3.8)
    assert result["votes"] == 28
    assert api.params()["inc"] == "ratings"


async def test_radiobrowser_tags_are_in_lower_case(api):
    url = "https://de1.api.radio-browser.info/json/stations/search"
    api.add(url, load("radiobrowser_stations"))

    await radiobrowser.search_stations(tag="Jazz")
    await radiobrowser.search_stations(tag="jazz")

    assert api.params()["tag"] == "jazz"
    assert len(api.requests) == 1


@pytest.mark.parametrize("entity", ["song", "release"])  # releases have no rating
async def test_musicbrainz_ratings_rejects_a_bad_entity(api, entity):
    with pytest.raises(ValueError, match="entity must be one of"):
        await musicbrainz.get_ratings(entity, MBID)
    api.assert_not_called()


async def test_listenbrainz_similar_recordings(api):
    api.add(
        "https://labs.api.listenbrainz.org/similar-recordings/json",
        load("listenbrainz_similar_recordings"),
    )

    similar = await listenbrainz.get_similar_recordings(MBID, limit=3)

    assert len(similar) == 3
    assert similar[0].recording_mbid != MBID
    assert similar[0].recording_name
    assert similar[0].score is not None
    params = api.params()
    assert params["recording_mbids"] == MBID
    assert "algorithm" in params


async def test_listenbrainz_similar_recordings_not_found(api):
    api.add(
        "https://labs.api.listenbrainz.org/similar-recordings/json",
        [],
    )

    assert await listenbrainz.get_similar_recordings(MBID) == []
