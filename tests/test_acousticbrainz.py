"""Tests for the AcousticBrainz tools, on recorded responses."""

import pytest

from groove_mcp.acousticbrainz import get_features, get_high_level, get_low_level
from groove_mcp.errors import NotFoundError, UpstreamUnavailableError

from .conftest import load

API = "https://acousticbrainz.org/api/v1"
ONE_MORE_TIME = "60fa767a-d85d-4991-82bc-4294e0b11ae7"  # Daft Punk
SPEAK_TO_ME = "96685213-a25c-4678-9a13-abd9ec81cf35"  # Pink Floyd
UNKNOWN = "00000000-0000-0000-0000-000000000000"


async def test_high_level(api):
    api.add(f"{API}/{ONE_MORE_TIME}/high-level", load("acousticbrainz_high_level"))

    high = await get_high_level(ONE_MORE_TIME)

    assert high.mbid == ONE_MORE_TIME
    assert high.artist == "Daft Punk"
    assert high.title == "One More Time"
    assert high.album == "Discovery"
    assert high.length and high.length > 300
    assert high.predictions["danceability"].value == "danceable"
    assert high.predictions["danceability"].probability > 0.5
    assert high.predictions["genre_tzanetakis"].value
    assert high.predictions[
        "genre_tzanetakis"
    ].all  # the distribution, e.g. {"jaz": ...}
    assert high.predictions["mood_happy"].value in ("happy", "not_happy")
    api.assert_called_once_with(f"{API}/{ONE_MORE_TIME}/high-level")


async def test_high_level_is_trimmed_before_caching(api):
    api.add(f"{API}/{ONE_MORE_TIME}/high-level", load("acousticbrainz_high_level"))

    await get_high_level(ONE_MORE_TIME)
    await get_high_level(ONE_MORE_TIME)  # served from the cache

    assert len(api.requests) == 1  # no "version" block reached the cache


async def test_high_level_not_found(api):
    api.add(f"{API}/{UNKNOWN}/high-level", {"message": "Not found"}, status=404)

    with pytest.raises(NotFoundError, match="No AcousticBrainz data"):
        await get_high_level(UNKNOWN)


async def test_low_level(api):
    api.add(f"{API}/{ONE_MORE_TIME}/low-level", load("acousticbrainz_low_level"))

    low = await get_low_level(ONE_MORE_TIME)

    assert low.mbid == ONE_MORE_TIME
    assert low.rhythm["bpm"] == pytest.approx(123.7, abs=0.1)
    assert low.tonal["key_key"] == "G"
    assert low.tonal["key_scale"] == "major"
    assert low.lowlevel["average_loudness"] > 0
    assert "dissonance" in low.lowlevel  # reduced to its mean
    assert "barkbands" not in low.lowlevel  # vector descriptors are dropped
    api.assert_called_once_with(f"{API}/{ONE_MORE_TIME}/low-level")


async def test_an_invalid_mbid_is_rejected(api):
    with pytest.raises(ValueError, match="Invalid MusicBrainz ID"):
        await get_high_level("not-a-uuid")
    api.assert_not_called()


async def test_features_in_one_batch(api):
    api.add(f"{API}/high-level", load("acousticbrainz_batch_high"))
    api.add(f"{API}/low-level", load("acousticbrainz_batch_low"))

    result = await get_features([ONE_MORE_TIME, SPEAK_TO_ME, UNKNOWN])

    by_mbid = {f.mbid: f for f in result["features"]}
    assert set(by_mbid) == {ONE_MORE_TIME, SPEAK_TO_ME}
    assert result["missing"] == [UNKNOWN]
    omt = by_mbid[ONE_MORE_TIME]
    assert omt.bpm == pytest.approx(123.7, abs=0.1)
    assert omt.key == "G major"
    assert omt.danceability.value == "danceable"
    assert "tzanetakis" in omt.genres
    assert "happy" in omt.moods
    assert omt.voice_instrumental.value in ("voice", "instrumental")
    # One query per level. The server ignores all but the first of repeated parameters.
    assert sorted(api.urls()) == [f"{API}/high-level", f"{API}/low-level"]
    for request in api.requests:
        assert request.url.params.get_list("recording_ids") == [
            f"{ONE_MORE_TIME};{SPEAK_TO_ME};{UNKNOWN}"
        ]


async def test_features_are_chunked_by_25(api):
    mbids = [f"{i:08d}-0000-0000-0000-000000000000" for i in range(30)]
    api.add(f"{API}/high-level", {"mbid_mapping": {}})
    api.add(f"{API}/low-level", {"mbid_mapping": {}})

    result = await get_features(mbids)

    assert result == {"features": [], "missing": mbids}
    for level in ("high-level", "low-level"):
        batches = [
            r.url.params["recording_ids"].split(";")
            for r in api.requests
            if r.url.path.endswith(level)
        ]
        assert batches == [mbids[:25], mbids[25:]]


async def test_features_are_cached_for_each_recording(api):
    api.add(f"{API}/high-level", load("acousticbrainz_batch_high"))
    api.add(f"{API}/low-level", load("acousticbrainz_batch_low"))
    first = await get_features([ONE_MORE_TIME, SPEAK_TO_ME, UNKNOWN])
    api.requests.clear()

    # Another order, another selection, and what AcousticBrainz does not know.
    again = await get_features([UNKNOWN, SPEAK_TO_ME, ONE_MORE_TIME])
    alone = await get_features([SPEAK_TO_ME.upper()])

    api.assert_not_called()
    assert again == {**first, "features": first["features"][::-1]}
    assert alone == {"features": first["features"][1:], "missing": []}


async def test_only_new_recordings_are_requested(api):
    api.add(f"{API}/high-level", load("acousticbrainz_batch_high"))
    api.add(f"{API}/low-level", load("acousticbrainz_batch_low"))
    await get_features([ONE_MORE_TIME])
    api.requests.clear()

    await get_features([ONE_MORE_TIME, SPEAK_TO_ME])

    asked = [r.url.params["recording_ids"] for r in api.requests]
    assert asked == [SPEAK_TO_ME, SPEAK_TO_ME]


async def test_features_when_the_api_is_down(api):
    api.add(f"{API}/high-level", load("acousticbrainz_batch_high"))
    api.add(f"{API}/low-level", load("acousticbrainz_batch_low"))
    await get_features([ONE_MORE_TIME])
    for level in ("high-level", "low-level"):
        api._routes[f"{API}/{level}"].clear()
        api.add(f"{API}/{level}", status=503)

    result = await get_features([ONE_MORE_TIME, SPEAK_TO_ME])

    # Not "missing": AcousticBrainz may have data for it.
    assert [f.mbid for f in result["features"]] == [ONE_MORE_TIME]
    assert result["missing"] == []
    assert result["unanswered"] == [SPEAK_TO_ME]
    with pytest.raises(UpstreamUnavailableError):
        await get_features([SPEAK_TO_ME])
