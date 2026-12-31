"""Tests for the Shazam tools, on recorded CSV charts and a track document."""

from pathlib import Path

import pytest

from groove_mcp.errors import GrooveError, UpstreamUnavailableError
from groove_mcp.shazam import get_chart, get_track

from .conftest import load

FIXTURES = Path(__file__).parent / "fixtures"
WWW = "https://www.shazam.com"
AMP = "https://amp.shazam.com"


async def test_world_chart_parses_csv(api):
    api.add(
        f"{WWW}/services/charts/csv/top-200/world/",
        content=FIXTURES.joinpath("shazam_chart_world.csv").read_bytes(),
    )

    chart = await get_chart(limit=3)

    assert len(chart) == 3
    assert chart[0].rank == 1
    assert chart[0].artist and chart[0].title
    api.assert_called_once_with(f"{WWW}/services/charts/csv/top-200/world/")


async def test_genre_path(api):
    api.add(
        f"{WWW}/services/charts/csv/genre/world/k-pop/",
        content=FIXTURES.joinpath("shazam_chart_world.csv").read_bytes(),
    )

    await get_chart(genre="K-Pop", limit=5)

    assert api.urls() == [f"{WWW}/services/charts/csv/genre/world/k-pop/"]


async def test_track_info(api):
    api.add(
        f"{AMP}/discovery/v5/en-US/US/iphone/-/track/549952578",
        load("shazam_track"),
    )

    track = await get_track(549952578)

    assert track.title == "drivers license"
    assert track.artist == "Olivia Rodrigo"
    assert track.isrc
    assert "apple_music" in track.links
    assert api.params() == {"shazamapiversion": "v3", "video": "v3"}


async def test_another_page_than_a_chart_is_not_cached(api):
    url = f"{WWW}/services/charts/csv/top-200/world/"
    api.add(url, content=b"<html>Down for maintenance</html>")
    api.add(url, content=FIXTURES.joinpath("shazam_chart_world.csv").read_bytes())

    with pytest.raises(UpstreamUnavailableError):
        await get_chart()

    assert await get_chart(limit=3)


async def test_an_empty_track_is_not_cached(api):
    url = f"{AMP}/discovery/v5/en-US/US/iphone/-/track/549952578"
    api.add(url, {})
    api.add(url, load("shazam_track"))

    with pytest.raises(GrooveError, match="no data"):
        await get_track(549952578)

    assert (await get_track(549952578)).title == "drivers license"


async def test_the_country_may_be_in_lower_case(api):
    url = f"{AMP}/discovery/v5/en-US/FR/iphone/-/track/549952578"
    api.add(url, load("shazam_track"))

    await get_track(549952578, country="fr")
    await get_track(549952578, country="FR")

    assert api.urls() == [url]
