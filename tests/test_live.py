"""Checks against the real APIs, to notice when one of them changes.

Not run by default: `pytest -m live`. Failures may come from the network.
"""

import json
import os
import re
from pathlib import Path

import pytest

from groove_mcp import genius, http, itunes, listenbrainz, server, similar
from groove_mcp.config import settings

pytestmark = pytest.mark.live

ARTIST = "056e4f3e-d505-4dad-8ec1-d04f521cbb56"
RELEASE = "76df3287-6cda-33eb-8e9a-044b5e15ffdd"
RELEASE_GROUP = "48117b90-a16e-34ca-a514-19c702df1158"

REAL_BUILD_CLIENT = http._build_client
REAL_SLEEP = http._sleep
GENIUS_TOKEN = settings.genius_access_token
LISTENBRAINZ_TOKEN = settings.listenbrainz_token
FANARTTV_KEY = settings.fanarttv_api_key
DISCOGS_TOKEN = settings.discogs_token


@pytest.fixture(autouse=True)
def network(api, monkeypatch):
    """Undo the isolation of conftest.py, except for the cache."""
    monkeypatch.setattr(http, "_build_client", REAL_BUILD_CLIENT)
    monkeypatch.setattr(http, "_sleep", REAL_SLEEP)
    monkeypatch.setattr(
        settings, "http_user_agent", os.environ.get("HTTP_USER_AGENT", "")
    )
    monkeypatch.setattr(settings, "listenbrainz_token", LISTENBRAINZ_TOKEN)


@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        ("music_track_lookup", {"title": "One More Time", "artist": "Daft Punk"},
         ["GBDUW0000053", "Romanthony", RELEASE_GROUP]),
        ("music_album_lookup", {"title": "Discovery", "artist": "Daft Punk"},
         ["724384960650", RELEASE_GROUP]),
        ("music_artist_lookup", {"name": "Daft Punk"}, [ARTIST, "Homework"]),
        # Homonyms: the Japanese singer, not the member of BLACKPINK.
        ("music_artist_lookup", {"name": "LiSA"}, ['"deezer_artist":11446160', "LEO-NiNE"]),
        (
            "music_artist_lookup",
            {"name": "Covenant (black metal)"},
            ["The Kovenant", '"deezer_artist":3186'],
        ),
        ("deezer_artist_overview", {"artist_id": 27}, ["Daft Punk"]),
        ("deezer_chart", {}, ["tracks", "albums"]),
        ("musicbrainz_lookup_isrc", {"isrc": "GBDUW0000053"}, ["One More Time"]),
        ("musicbrainz_release_info", {"mbid": RELEASE}, ["Mysterons"]),
        ("coverart_get", {"release_mbid": RELEASE}, ['"front":true', "1200"]),
        ("itunes_search_albums", {"query": "Daft Punk Discovery"}, ["Discovery"]),
        ("listenbrainz_sitewide_top_tracks", {"limit": 3}, ["recording_name"]),
        ("listenbrainz_similar_artists", {"artist_mbid": ARTIST}, ["artist_mbid"]),
        pytest.param(
            "listenbrainz_artist_top_recordings", {"artist_mbid": ARTIST},
            ["listen_count"],
            marks=pytest.mark.skipif(
                not LISTENBRAINZ_TOKEN, reason="needs LISTENBRAINZ_TOKEN"
            ),
        ),
        ("listenbrainz_metadata_lookup",
         {"recording_name": "One More Time", "artist_name": "Daft Punk"},
         ["GBDUW0000053"]),
        ("acousticbrainz_high_level",
         {"recording_mbid": "60fa767a-d85d-4991-82bc-4294e0b11ae7"},  # One More Time
         ["danceability", "One More Time"]),
        ("acousticbrainz_low_level",
         {"recording_mbid": "60fa767a-d85d-4991-82bc-4294e0b11ae7"},
         ["bpm", "key_key"]),
        ("acousticbrainz_features",
         {"recording_mbids": ["60fa767a-d85d-4991-82bc-4294e0b11ae7",
                              "00000000-0000-0000-0000-000000000000"]},
         ['"bpm"', '"missing"']),
        ("apple_chart_songs", {"country": "fr", "limit": 5}, ["entries", "country"]),
        ("apple_chart_albums", {"country": "us", "limit": 3}, ["albums"]),
        ("shazam_chart", {"genre": "pop", "limit": 5}, ["rank", "artist"]),
        ("shazam_track", {"track_id": 549952578}, ["drivers license", "isrc"]),
        ("kworb_spotify_chart", {"country": "fr", "limit": 5}, ["rank", "daily"]),
        ("kworb_spotify_chart",
         {"country": "fr", "period": "weekly_totals", "limit": 5}, ["weeks", "total"]),
        ("kworb_apple_chart", {"country": "fr", "limit": 5}, ["rank"]),
        ("kworb_apple_chart", {"limit": 5}, ["days", "daily", "total"]),
        ("kworb_apple_chart", {"country": "gb", "limit": 5}, ["rank"]),
        ("shazam_track", {"track_id": 549952578, "country": "fr"}, ["drivers license"]),
        ("vocadb_search_songs", {"query": "Senbonzaku", "limit": 1}, ["千本桜", "黒うさP"]),
        ("vocadb_search_artists", {"query": "DECO", "limit": 1}, ["DECO*27"]),
        ("imslp_search", {"query": "Frédéric Chopin", "kind": "composer"},
         ["Chopin, Frédéric"]),
        ("radiobrowser_search_stations", {"tag": "Jazz", "limit": 3}, ['"uuid"']),
        ("archiveorg_search", {"query": 'creator:"Grateful Dead" AND date:1977*'}, ["Grateful Dead"]),
        ("archiveorg_item", {"identifier": "4Lh2024-09-13.AKGCK62.Flac24"}, ["Harvest Moon"]),
        ("anilist_search", {"query": "Naruto"}, ["NARUTO"]),
        ("anilist_media", {"media_id": 20}, ["Studio Pierrot", "SEQUEL"]),
        # The original song, not one of its many covers.
        ("vocadb_search_songs", {"query": "千本桜", "limit": 1}, ["黒うさP", "vocadb.net"]),
        ("imslp_search", {"query": "Chopin Nocturne"}, ["Chopin"]),
        ("radiobrowser_search_stations", {"tag": "jazz", "limit": 3}, ['"uuid"']),
        ("musicbrainz_ratings", {"entity": "recording", "mbid": "60fa767a-d85d-4991-82bc-4294e0b11ae7"}, ["rating", "votes"]),
        ("listenbrainz_similar_recordings", {"recording_mbid": "60fa767a-d85d-4991-82bc-4294e0b11ae7", "limit": 3}, ["recording_mbid"]),
        ("lrclib_search_lyrics",
         {"query": "One More Time", "artist_name": "Daft Punk"},
         ["has_plain_lyrics"]),
        ("theaudiodb_search_artists", {"query": "Simon & Garfunkel"},
         ["Simon & Garfunkel"]),
        ("wikipedia_artist", {"artist_mbid": ARTIST, "lang": "fr"}, ["groupe"]),
    ],
)  # fmt: skip
async def test_live(name, arguments, expected):
    await check(name, arguments, expected)


async def test_live_playlist():
    result = await server.mcp.call_tool(
        "music_playlist_build", {"artists": ["Daft Punk"], "duration_minutes": 60}
    )

    playlist = json.loads(result.content[0].text)
    assert playlist["duration"].startswith(("57:", "58:", "59:", "1:0"))
    assert len(playlist["tracks_per_artist"]) == 11
    rows = Path(playlist["file"]).read_text().splitlines()[1:]
    assert len(rows) == playlist["track_count"]
    assert all(re.search(r",[A-Z]{2}[A-Z0-9]{10},", row) for row in rows)


async def test_live_playlist_by_songs_and_lookup_of_their_years():
    songs = ["Diana Ross - I'm Coming Out", "Years & Years - King"]
    result = await server.mcp.call_tool(
        "music_playlist_build", {"tracks": songs, "since": 2006}
    )

    playlist = json.loads(result.content[0].text)
    assert playlist["track_count"] == 2
    assert "1980" in playlist["outside_period"][0]  # 2003 on Deezer
    assert len(playlist["outside_period"]) == 1


async def test_live_suggestions():
    """Nothing resembles these titles, which are transcriptions."""
    songs = ["Kino - Gruppa krovi", "Zemfira - Iskala", "Janne Da Arc - Gekkouka"]
    result = await server.mcp.call_tool(
        "music_playlist_build", {"tracks": ["Gala - Freed From Desire", *songs]}
    )

    kino, zemfira, janne = json.loads(result.content[0].text)["not_found"]
    assert "Группа крови by Кино" in kino["did_you_mean"]
    assert "искала by земфира" in " ".join(zemfira["did_you_mean"]).casefold()
    assert "月光花" in janne["songs_of_artist"]


async def test_live_playlist_of_the_charts():
    result = await server.mcp.call_tool(
        "music_playlist_build", {"chart": "fr", "duration_minutes": 60}
    )
    result = json.loads(result.content[0].text)

    assert result["notes"][0] == "Charts of the day (FR): Spotify, Apple Music"
    assert result["track_count"] > 12


async def test_live_playlist_of_a_style():
    result = await server.mcp.call_tool(
        "music_playlist_build", {"style": "city pop", "duration_minutes": 60}
    )

    playlist = json.loads(result.content[0].text)
    assert playlist["duration"].startswith(("57:", "58:", "59:", "1:0"))
    assert "Miki Matsubara" in " ".join(playlist["tracks"])


async def test_live_similar_artists():
    found = await similar.find_similar_artists({969: "X JAPAN"}, set(), 12)

    names = {a["name"].casefold() for a in found}
    assert {"luna sea", "versailles"} <= names
    assert not {"metallica", "the beatles"} & names


async def test_live_release_years():
    songs = {("Power Trip", "Executioner's Tax (Swing of the Axe)"): 2017}
    assert await itunes.get_release_years(songs) == songs


@pytest.mark.skipif(not GENIUS_TOKEN, reason="needs GENIUS_ACCESS_TOKEN")
@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        ("genius_search_songs", {"query": "Daft Punk One More Time"}, ["71255"]),
        ("genius_song_info", {"song_id": 71255}, ["Eddie Johns", "Romanthony"]),
        ("genius_song_annotations", {"song_id": 71255}, ["fragment", "body"]),
        ("genius_artist_info", {"artist_id": 13585}, ["Daft Punk", "description"]),
        ("genius_artist_songs", {"artist_id": 13585}, ["Get Lucky"]),
    ],
)
async def test_live_genius(name, arguments, expected, monkeypatch):
    monkeypatch.setattr(settings, "genius_access_token", GENIUS_TOKEN)
    await check(name, arguments, expected)


@pytest.mark.skipif(not FANARTTV_KEY, reason="needs FANARTTV_API_KEY")
@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        ("fanarttv_artist", {"artist_mbid": ARTIST}, ["Daft Punk", "assets.fanart.tv"]),
        (
            "fanarttv_album",
            {"release_group_mbid": RELEASE_GROUP},
            ["Daft Punk", "albumcover"],
        ),
    ],
)
async def test_live_fanarttv(name, arguments, expected, monkeypatch):
    monkeypatch.setattr(settings, "fanarttv_api_key", FANARTTV_KEY)
    await check(name, arguments, expected)


@pytest.mark.skipif(not DISCOGS_TOKEN, reason="needs DISCOGS_TOKEN")
@pytest.mark.parametrize(
    ("name", "arguments", "expected"),
    [
        (
            "discogs_search",
            {"query": "Daft Punk Discovery", "type": "release", "limit": 3},
            ["Discovery"],
        ),
        ("discogs_search", {"barcode": "724384960612"}, ["Discovery"]),
        ("discogs_release", {"release_id": 2879}, ["Romanthony", "V2940"]),
        ("discogs_master", {"master_id": 26647}, ["Discovery", '"main_release":2879']),
        ("discogs_artist", {"artist_id": 1289}, ["Daft Punk", "Thomas Bangalter"]),
    ],
)
async def test_live_discogs(name, arguments, expected, monkeypatch):
    monkeypatch.setattr(settings, "discogs_token", DISCOGS_TOKEN)
    await check(name, arguments, expected)


@pytest.mark.skipif(not GENIUS_TOKEN, reason="needs GENIUS_ACCESS_TOKEN")
async def test_live_genius_release_years(monkeypatch):
    monkeypatch.setattr(settings, "genius_access_token", GENIUS_TOKEN)
    songs = {("Possessed", "The Exorcist"): 1985, ("Metallica", "One"): 1988}
    assert await genius.get_release_years(songs) == songs


@pytest.mark.skipif(not LISTENBRAINZ_TOKEN, reason="LISTENBRAINZ_TOKEN is not set")
async def test_listenbrainz_can_replace_musicbrainz():
    """Its answers have to keep the link to Deezer that proves who an artist is."""
    title, mbids = await listenbrainz.find_song("LiSA", "Crossing Field")
    artist = await listenbrainz.get_artist(mbids[0])

    assert (title.casefold(), artist.name) == ("crossing field", "LiSA")
    assert "https://www.deezer.com/artist/11446160" in str(artist.links)
    assert {g.primary_type for g in artist.release_groups} >= {"Album", "EP"}


async def check(name, arguments, expected):
    result = await server.mcp.call_tool(name, arguments)

    text = result.content[0].text
    json.loads(text)
    for fragment in expected:
        assert fragment in text


async def test_live_japanese_songs_are_found_by_their_latin_title():
    result = await server.mcp.call_tool(
        "music_playlist_build", {"chart": "jp", "chart_tracks": 20, "save": False}
    )

    result = json.loads(result.content[0].text)
    assert result["track_count"] == 20
    missing = [n for n in result["notes"] if "not found on Deezer" in n]
    assert "".join(missing).count(";") < 5  # most of them were missing without it


async def test_live_exact_number_of_songs_of_a_chart():
    result = await server.mcp.call_tool(
        "music_playlist_build", {"chart": "ro", "chart_tracks": 20, "save": False}
    )

    assert json.loads(result.content[0].text)["track_count"] == 20
