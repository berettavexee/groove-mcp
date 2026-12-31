"""Tests for the kworb chart scraper, on a recorded page (first rows kept)."""

from pathlib import Path

import pytest

from groove_mcp import cache, kworb
from groove_mcp.errors import UpstreamUnavailableError
from groove_mcp.kworb import apple_chart, spotify_chart

FIXTURES = Path(__file__).parent / "fixtures"
API = "https://kworb.net"
PAGE = FIXTURES.joinpath("kworb_spotify_fr_daily.html").read_bytes()


async def test_spotify_chart_parses_rows(api):
    api.add(f"{API}/spotify/country/fr_daily.html", content=PAGE)

    chart = await spotify_chart("FR", limit=3)

    assert len(chart) == 3
    first = chart[0]
    assert first.rank == 1
    assert first.artist == "L2B"
    assert first.title == "Dedans"
    assert first.kworb_track == "76afFB8dlUYFhW1INRfi01"
    assert first.peak == 1
    assert first.days == 54
    assert first.weeks is None
    assert first.daily == 380045
    assert first.weekly == 2618455
    assert first.total == 13707125
    api.assert_called_once_with(f"{API}/spotify/country/fr_daily.html")


async def test_spotify_chart_periods(api):
    for period in ("weekly", "daily_totals", "weekly_totals"):
        api.add(f"{API}/spotify/country/us_{period}.html", content=PAGE)

    await spotify_chart("us", "weekly")
    await spotify_chart("us", "daily_totals")
    await spotify_chart("us", "weekly_totals")

    assert api.urls() == [
        f"{API}/spotify/country/us_weekly.html",
        f"{API}/spotify/country/us_daily_totals.html",
        f"{API}/spotify/country/us_weekly_totals.html",
    ]


async def test_spotify_chart_rejects_a_bad_period(api):
    with pytest.raises(ValueError, match="Invalid period"):
        await spotify_chart("fr", "monthly")
    api.assert_not_called()


async def test_apple_chart_worldwide(api):
    api.add(f"{API}/apple_songs/index.html", content=PAGE)

    chart = await apple_chart(limit=2)

    assert chart[0].rank == 1
    api.assert_called_once_with(f"{API}/apple_songs/index.html")


def page(name: str) -> bytes:
    return FIXTURES.joinpath(f"{name}.html").read_bytes()


async def test_weekly_chart(api):
    url = f"{API}/spotify/country/fr_weekly.html"
    api.add(url, content=page("kworb_spotify_fr_weekly"))

    first = (await spotify_chart("fr", "weekly"))[0]

    assert (first.rank, first.title) == (1, "Dedans")
    assert (first.peak, first.weeks, first.days) == (1, 7, None)
    assert (first.daily, first.weekly, first.total) == (None, 2746638, 11927233)


async def test_totals_have_no_ranks(api):
    url = f"{API}/spotify/country/fr_daily_totals.html"
    api.add(url, content=page("kworb_spotify_fr_daily_totals"))

    chart = await spotify_chart("fr", "daily_totals")

    assert [e.rank for e in chart] == [1, 2, 3]
    assert chart[0].artist == "Ninho"
    assert chart[0].title == "La vie qu'on mène"
    assert (chart[0].days, chart[0].peak) == (2840, 2)
    assert chart[0].total == 305808207


async def test_apple_chart_worldwide_has_points(api):
    api.add(f"{API}/apple_songs/index.html", content=page("kworb_apple_world"))

    first = (await apple_chart())[0]

    assert (first.artist, first.title) == ("Tate McRae", "Housewife")
    assert (first.days, first.peak) == (76, 1)
    assert (first.daily, first.weekly) == (13284, None)
    assert first.total == 1_031_000  # "1.031", in millions


async def test_apple_chart_of_a_country_only_has_ranks(api):
    api.add(f"{API}/charts/apple_s/fr.html", content=page("kworb_apple_fr"))

    chart = await apple_chart("FR")

    assert [(e.rank, e.change) for e in chart] == [(1, "="), (2, "+2"), (3, "-1")]
    assert (chart[0].artist, chart[0].title) == ("L2B", "Dedans")
    assert chart[0].peak is chart[0].daily is None


async def test_only_the_top_of_a_page_is_cached(api, monkeypatch):
    monkeypatch.setattr(kworb, "MAX_CHART", 2)
    url = f"{API}/spotify/country/fr_daily_totals.html"
    api.add(url, content=page("kworb_spotify_fr_daily_totals"))

    await spotify_chart("fr", "daily_totals")

    path = "/spotify/country/fr_daily_totals.html"
    assert len(cache.get_cache().get("kworb", path)) == 2


async def test_a_page_without_a_chart_does_not_replace_the_last_one(api):
    url = f"{API}/spotify/country/fr_daily.html"
    api.add(url, content=PAGE)
    chart = await spotify_chart("fr")
    cache.get_cache()._conn.execute("UPDATE cache SET expires_at = 1")
    api._routes[url].clear()
    api.add(url, content=b"<html>Down for maintenance</html>")

    with cache.collect_stale_notes() as notes:
        assert await spotify_chart("fr") == chart

    assert "without a chart" in notes[0]


async def test_a_page_without_a_chart_is_an_error(api):
    api.add(f"{API}/apple_songs/index.html", content=b"<html>Maintenance</html>")

    with pytest.raises(UpstreamUnavailableError):
        await apple_chart()


@pytest.mark.parametrize("code", ["GB", "uk"])
async def test_the_united_kingdom_has_two_codes(api, code):
    """kworb uses one for Spotify and the other for Apple Music."""
    spotify = f"{API}/spotify/country/gb_daily.html"
    apple = f"{API}/charts/apple_s/uk.html"
    api.add(spotify, content=PAGE)
    api.add(apple, content=page("kworb_apple_fr"))

    await spotify_chart(code)
    await apple_chart(code)

    assert api.urls() == [spotify, apple]
