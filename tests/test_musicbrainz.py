"""Tests for MusicBrainz metadata tools, on recorded responses."""

import pytest

from groove_mcp import musicbrainz as mb
from groove_mcp.cache import get_cache
from groove_mcp.errors import NotFoundError

from .conftest import load

API = "https://musicbrainz.org/ws/2"
ARTIST = "056e4f3e-d505-4dad-8ec1-d04f521cbb56"
RECORDING = "60fa767a-d85d-4991-82bc-4294e0b11ae7"
RELEASE = "76df3287-6cda-33eb-8e9a-044b5e15ffdd"
RELEASE_GROUP = "48117b90-a16e-34ca-a514-19c702df1158"


async def test_search_recordings(api):
    api.add(f"{API}/recording", load("musicbrainz_search_recordings"))

    result = await mb.search_recordings('recording:"One More Time"', 500, -1)

    assert result.count > 0
    assert result.recordings[0].title == "One More Time"
    assert result.recordings[0].score == 100
    assert result.recordings[0].artist_credit[0]["name"] == "Daft Punk"
    assert api.params() == {
        "fmt": "json",
        "query": 'recording:"One More Time"',
        "limit": "100",
        "offset": "0",
    }


async def test_search_releases(api):
    api.add(f"{API}/release", load("musicbrainz_search_releases"))

    result = await mb.search_releases("barcode:724384960650", 2)

    release = result.releases[0]
    assert release.title == "Discovery"
    assert release.barcode == "724384960650"
    assert release.release_group.id == RELEASE_GROUP
    assert release.label_info[0]["name"] == "ADA France"


async def test_search_artists(api):
    api.add(f"{API}/artist", load("musicbrainz_search_artists"))

    result = await mb.search_artists("Daft Punk", 5)

    assert result.artists[0].id == ARTIST
    assert result.artists[0].area == "France"


async def test_get_recording(api):
    api.add(f"{API}/recording/{RECORDING}", load("musicbrainz_recording"))

    recording = await mb.get_recording(RECORDING)

    assert recording.title == "One More Time"
    assert "GBDUW0000053" in recording.isrcs
    assert mb.credit_name(recording.artist_credit) == "Daft Punk"
    roles = {(c["role"], c["name"]) for c in recording.credits}
    assert ("producer", "Thomas Bangalter") in roles
    assert ("vocal", "Romanthony") in roles
    assert ("composer", "Thomas Bangalter") in roles  # comes from the work
    groups = [r["release_group_mbid"] for r in recording.releases]
    assert len(groups) == len(set(groups))  # one edition per album
    assert RELEASE_GROUP in groups
    assert recording.release_count == 4


async def test_get_release(api):
    api.add(f"{API}/release/{RELEASE}", load("musicbrainz_release"))

    release = await mb.get_release(RELEASE)

    assert release.title == "Dummy"
    assert release.date == "1994-08-22"
    assert release.label_info[0]["name"]
    assert release.release_group.primary_type == "Album"
    assert release.media[0]["tracks"][0]["title"] == "Mysterons"
    assert release.media[0]["tracks"][0]["recording_mbid"]


async def test_get_artist(api):
    api.add(f"{API}/artist/{ARTIST}", load("musicbrainz_artist"))

    artist = await mb.get_artist(ARTIST)

    assert artist.name == artist.sort_name == "Daft Punk"
    assert artist.type == "Group"
    assert artist.begin_area == "Paris"
    assert artist.life_span["end"] == "2021-02-22"
    assert "ダフト・パンク" in artist.aliases
    assert "Da Funk" not in artist.aliases  # a mere search hint
    assert artist.genres
    assert artist.links["wikidata"] == ["https://www.wikidata.org/wiki/Q185828"]


async def test_get_release_group(api):
    api.add(f"{API}/release-group/{RELEASE_GROUP}", load("musicbrainz_release_group"))

    group = await mb.get_release_group(RELEASE_GROUP)

    assert group.title == "Discovery"
    assert group.first_release_date == "2001-02-26"
    assert group.links["wikidata"]


async def test_discography(api):
    api.add(f"{API}/release-group", load("musicbrainz_release_groups"))

    result = await mb.get_artist_release_groups(ARTIST, "album", 3)

    assert result["count"] == 53
    dates = [g.first_release_date for g in result["release_groups"]]
    assert dates == sorted(dates)
    assert api.params()["type"] == "album"

    with pytest.raises(ValueError, match="type must be one of"):
        await mb.get_artist_release_groups(ARTIST, "vinyl")


async def test_recordings_by_isrc(api):
    api.add(f"{API}/isrc/GBDUW0000053", load("musicbrainz_isrc"))

    recordings = await mb.get_recordings_by_isrc("gb-duw-00-00053")

    assert [r.id for r in recordings] == [RECORDING]


async def test_unknown_isrc(api):
    api.add(f"{API}/isrc/GBDUW0000099", {"error": "Not Found"}, status=404)

    with pytest.raises(NotFoundError, match="GBDUW0000099"):
        await mb.get_recordings_by_isrc("GBDUW0000099")


@pytest.mark.parametrize("mbid", ["", "abc", "../artist", f"{ARTIST}/x"])
async def test_invalid_mbids_are_rejected(api, mbid):
    with pytest.raises(ValueError, match="Invalid MusicBrainz ID"):
        await mb.get_artist(mbid)
    api.assert_not_called()


async def test_rate_limit_is_enforced(api):
    api.add(f"{API}/artist", {"count": 0, "offset": 0, "artists": []})

    await mb.search_artists("a")
    await mb.search_artists("b")

    assert api.sleeps and api.sleeps[-1] > 0.9


async def test_old_recordings_are_cached_for_long(api):
    api.add(f"{API}/recording/{RECORDING}", load("musicbrainz_recording"))

    await mb.get_recording(RECORDING)

    _, created_at, expires_at = get_cache().lookup(
        "musicbrainz",
        f"/recording/{RECORDING}",
        {"fmt": "json", "inc": " ".join(mb.RECORDING_INC)},
    )
    assert expires_at - created_at == pytest.approx(30 * 86400)
