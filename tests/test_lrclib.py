"""Tests for LRCLIB lyrics tools, on recorded responses (lyrics removed)."""

from groove_mcp.lrclib import get_lyrics, get_lyrics_by_id, search_lyrics

from .conftest import load

API = "https://lrclib.net/api"


async def test_search_with_free_text(api):
    api.add(f"{API}/search", load("lrclib_search"))

    tracks = await search_lyrics("Daft Punk One More Time", limit=2)

    assert len(tracks) == 2
    assert tracks[0].name == "One More Time"
    assert tracks[0].plain_lyrics == "(lyrics)"
    assert api.params() == {"q": "Daft Punk One More Time"}


async def test_search_filters_are_not_combined_with_free_text(api):
    # The API ignores the filters when "q" is present.
    api.add(f"{API}/search", load("lrclib_search"))

    await search_lyrics("One More Time", "Daft Punk", "Discovery")

    assert api.params() == {
        "track_name": "One More Time",
        "artist_name": "Daft Punk",
        "album_name": "Discovery",
    }


async def test_fractional_durations_are_accepted(api):
    api.add(f"{API}/search", [{**load("lrclib_get"), "duration": 345.234286}])

    assert (await search_lyrics("x"))[0].duration == 345.234286


async def test_get_lyrics(api):
    api.add(f"{API}/get", load("lrclib_get"))

    track = await get_lyrics("One More Time", "Daft Punk", "Discovery", 320.4)

    assert track.synced_lyrics.startswith("[00:01.00]")
    assert api.params()["duration"] == "320"


async def test_get_lyrics_by_id(api):
    api.add(f"{API}/get/250327", load("lrclib_get"))

    assert (await get_lyrics_by_id(250327)).id == 250327


async def test_lyrics_not_found(api):
    api.add(f"{API}/get", {"name": "TrackNotFound", "statusCode": 404}, status=404)

    assert await get_lyrics("Nonexistent Song", "Unknown Artist") is None
