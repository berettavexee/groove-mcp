"""Tests for ListenBrainz tools, on recorded responses (user name replaced)."""

import pytest

from groove_mcp import cache
from groove_mcp import listenbrainz as lb
from groove_mcp.config import settings
from groove_mcp.errors import GrooveError, NotFoundError

from .conftest import load

API = "https://api.listenbrainz.org/1"
LABS = "https://labs.api.listenbrainz.org"
ARTIST = "056e4f3e-d505-4dad-8ec1-d04f521cbb56"
RECORDING = "60fa767a-d85d-4991-82bc-4294e0b11ae7"


async def test_an_unknown_artist_is_not_cached(api):
    api.add(f"{API}/metadata/artist/", [])

    with pytest.raises(NotFoundError, match="does not know"):
        await lb.get_artist(ARTIST)

    assert cache.get_cache().stats()["total_entries"] == 0


async def test_user_stats_are_gathered_from_several_endpoints(api):
    api.add(f"{API}/user/someone/listen-count", load("listenbrainz_count"))
    for entity in ("artists", "releases", "recordings"):
        api.add(f"{API}/stats/user/someone/{entity}", load(f"listenbrainz_{entity}"))

    stats = await lb.get_user_stats("someone")

    assert stats.total_listen_count == 220287
    assert stats.total_artists == 8629
    assert stats.total_recordings == 33900
    assert stats.top_artists[0].artist_name == "Wax Tailor"
    assert stats.top_releases[0].release_name == "Filling Up the City Skies"


async def test_user_top_artists(api):
    api.add(f"{API}/stats/user/someone/artists", load("listenbrainz_artists"))

    artists = await lb.get_user_top_artists("someone", 2, "this_month")

    assert artists[0].artist_mbid == "c24b47a1-2f52-44f3-a3c6-374dca844731"
    assert artists[0].listen_count == 4298
    # The parameter is "count": "limit" is silently ignored.
    assert api.params() == {"count": "2", "range": "this_month"}


async def test_user_top_tracks_have_a_name(api):
    api.add(f"{API}/stats/user/someone/recordings", load("listenbrainz_recordings"))

    tracks = await lb.get_user_top_tracks("someone", 2)

    assert tracks[0].recording_name == "Just for a Day (Sunday)"
    assert tracks[0].artist_name == "TM Juke"


async def test_stats_not_computed_yet(api):
    api.add(f"{API}/stats/user/someone/artists", status=204, content=b"")

    assert await lb.get_user_top_artists("someone") == []


async def test_unknown_user(api):
    api.add("*", {"code": 404, "error": "Cannot find user"}, status=404)

    with pytest.raises(NotFoundError, match="user not found"):
        await lb.get_user_top_artists("nobody/../x")
    assert b"nobody%2F..%2Fx" in api.requests[0].url.raw_path


async def test_sitewide(api):
    api.add(f"{API}/stats/sitewide/artists", load("listenbrainz_artists"))
    api.add(f"{API}/stats/sitewide/recordings", load("listenbrainz_recordings"))

    assert (await lb.get_sitewide_top_artists(10))[0].artist_name == "Wax Tailor"
    assert (await lb.get_sitewide_top_tracks(10))[0].recording_name


async def test_recent_listens_are_live(api):
    api.add(f"{API}/user/someone/listens", load("listenbrainz_listens"))

    listens = await lb.get_user_recent_listens("someone", 2)
    await lb.get_user_recent_listens("someone", 2)

    assert listens[0].track_name == "Some Resolve"
    assert listens[0].listened_at == 1771414109
    assert listens[0].recording_mbid
    assert len(api.requests) == 2


async def test_playing_now(api):
    listens = load("listenbrainz_listens")["payload"]["listens"]
    api.add(f"{API}/user/someone/playing-now", load("listenbrainz_playing_now"))
    api.add(f"{API}/user/someone/playing-now", {"payload": {"listens": listens[:1]}})

    assert await lb.get_user_listening_now("someone") is None
    playing = await lb.get_user_listening_now("someone")
    assert playing.track_name == "Some Resolve"


async def test_similar_artists(api):
    api.add(f"{LABS}/similar-artists/json", load("listenbrainz_similar_artists"))

    artists = await lb.get_similar_artists(ARTIST, 2)

    assert len(artists) == 2
    assert artists[0].name == "Nile Rodgers"


async def test_artist_top_recordings(api):
    api.add(
        f"{API}/popularity/top-recordings-for-artist/{ARTIST}",
        load("listenbrainz_popularity"),
    )

    tracks = await lb.get_artist_top_recordings(ARTIST, 1)

    assert [t.recording_name for t in tracks] == ["Harder, Better, Faster, Stronger"]
    assert tracks[0].listen_count == 2536925
    assert tracks[0].user_count == 220546


async def test_metadata_lookup(api):
    api.add(f"{LABS}/recording-search/json", load("listenbrainz_recording_search"))
    api.add(f"{API}/metadata/recording/", load("listenbrainz_metadata"))

    found = await lb.get_metadata_for_recording("One more time", "daft punk")

    assert found.recording_mbid == RECORDING
    assert found.release_name == "Discovery"
    assert found.year == 2001
    assert "GBDUW0000053" in found.isrcs
    assert found.credits[0]["name"] == "Romanthony"
    assert "electronic" in found.tags


async def test_metadata_lookup_refuses_a_poor_match(api):
    api.add(f"{LABS}/recording-search/json", load("listenbrainz_recording_search"))

    assert await lb.get_metadata_for_recording("Yesterday", "The Beatles") is None


async def test_token_is_only_sent_to_the_main_api(api, monkeypatch):
    monkeypatch.setattr(settings, "listenbrainz_token", "tok")
    api.add(f"{API}/user/someone/listens", load("listenbrainz_listens"))
    api.add(f"{LABS}/recording-search/json", [])

    await lb.get_user_recent_listens("someone")
    await lb.search_recordings("x")

    assert api.requests[0].headers["Authorization"] == "Token tok"
    assert "Authorization" not in api.requests[1].headers


async def test_invalid_range_is_explained(api):
    api.add("*", {"code": 400, "error": "Invalid range: x"}, status=400)

    with pytest.raises(GrooveError, match="Invalid range: x"):
        await lb.get_sitewide_top_artists(1, "x")
