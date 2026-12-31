"""Tests for Wikipedia summaries, on recorded responses."""

import pytest

from groove_mcp import cache, wikipedia
from groove_mcp.errors import NotFoundError, UpstreamUnavailableError

from .conftest import load

WIKIDATA = "https://www.wikidata.org/w/api.php"
LINKS = {"wikidata": ["https://www.wikidata.org/wiki/Q185828"]}
ARTIST = "056e4f3e-d505-4dad-8ec1-d04f521cbb56"


async def test_artist_summary(api):
    api.add(f"https://musicbrainz.org/ws/2/artist/{ARTIST}", load("musicbrainz_artist"))
    api.add(WIKIDATA, load("wikidata_entity"))
    api.add(
        "https://fr.wikipedia.org/api/rest_v1/page/summary/Daft_Punk",
        load("wikipedia_summary"),
    )

    summary = await wikipedia.get_artist_summary(ARTIST, "fr")

    assert summary.lang == "fr"
    assert summary.extract.startswith("Daft Punk est un groupe français")
    assert summary.url == "https://fr.wikipedia.org/wiki/Daft_Punk"


async def test_a_busy_wikidata_is_not_a_missing_article(api):
    """It answers with HTTP 200, and must be asked again the next time."""
    api.add(WIKIDATA, {"error": {"code": "too-busy", "info": "Too busy"}})

    with pytest.raises(UpstreamUnavailableError, match="Too busy"):
        await wikipedia.get_summary_from_links(LINKS, "fr")

    assert cache.get_cache().stats()["total_entries"] == 0


async def test_falls_back_to_english(api):
    api.add(WIKIDATA, load("wikidata_entity"))
    api.add(
        "https://en.wikipedia.org/api/rest_v1/page/summary/Daft_Punk",
        {"title": "Daft Punk", "extract": "French duo"},
    )

    summary = await wikipedia.get_summary_from_links(LINKS, "de")

    assert (summary.lang, summary.extract) == ("en", "French duo")


async def test_languages_do_not_share_the_cache(api):
    for lang in ("fr", "en"):
        api.add(
            f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/Daft_Punk",
            {"title": "Daft Punk", "extract": lang},
        )

    assert (await wikipedia.get_summary("Daft Punk", "fr")).extract == "fr"
    assert (await wikipedia.get_summary("Daft Punk", "en")).extract == "en"


async def test_titles_are_escaped(api):
    api.add("*", {"title": "AC/DC"})

    await wikipedia.get_summary("AC/DC", "en")

    assert api.requests[0].url.raw_path.startswith(b"/api/rest_v1/page/summary/AC%2FDC")


async def test_without_wikidata_link(api):
    with pytest.raises(NotFoundError, match="no Wikidata link"):
        await wikipedia.get_summary_from_links(None)


@pytest.mark.parametrize("lang", ["", "FR", "evil.com/", "fr.x"])
async def test_language_is_validated(api, lang):
    # It ends up in the host name.
    with pytest.raises(ValueError, match="language code"):
        await wikipedia.get_summary_from_links(LINKS, lang)
    api.assert_not_called()
