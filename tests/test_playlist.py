"""Tests for the playlist builder."""

import csv
import json
from itertools import pairwise
from pathlib import Path

import httpx
import pytest

from groove_mcp import config, http, playlist
from groove_mcp.config import settings
from groove_mcp.errors import GrooveError, NotFoundError, UpstreamUnavailableError

DEEZER = "https://api.deezer.com"
MB = "https://musicbrainz.org/ws/2/recording"
ITUNES = "https://itunes.apple.com/search"
GENIUS = "https://api.genius.com/search"
LISTENBRAINZ = "https://labs.api.listenbrainz.org/recording-search/json"
SOUNDIIZ = "https://soundiiz.com/go/import-playlist"
NAMES = {1: "Alpha", 2: "Bravo", 3: "Charlie", 4: "Delta"}


@pytest.fixture(autouse=True)
def unknown_to_musicbrainz(api):
    """Similar artists come from Deezer; see test_similar.py for the others."""
    api.add("https://musicbrainz.org/ws/2/artist", {"artists": []})


def track(artist_id, number, title=None, duration=240, **extra):
    return {
        "id": artist_id * 1000 + number,
        "title": title or f"Song {number}",
        "duration": duration,
        "readable": True,
        "artist": {"id": artist_id, "name": NAMES[artist_id]},
        "album": {"id": artist_id, "title": "Album"},
        **extra,
    }


def isrc(track_id):
    return f"FRZ0320{track_id:05}"  # assigned in 2020


def details(track_id, year=2020):
    return {"id": track_id, "isrc": isrc(track_id), "release_date": f"{year}-01-01"}


def mb_answer(years):
    """MusicBrainz recordings, from years by track ID."""
    return {"count": len(years), "offset": 0, "recordings": [
        {"id": "x", "title": "x", "isrcs": [isrc(i), "USAAA9900001"],
         "first-release-date": f"{year}-05-01"}
        for i, year in years.items()
    ]}  # fmt: skip


def itunes_answer(*songs):
    """iTunes tracks, from (artist, title, year)."""
    return {"results": [
        {"artistName": artist, "trackName": title, "releaseDate": f"{year}-01-01"}
        for artist, title, year in songs
    ]}  # fmt: skip


@pytest.fixture
def catalog(api):
    """Four artists with 20 tracks each; the first one is similar to the others."""
    api.add(ITUNES, itunes_answer())
    artists = [{"id": i, "name": n, "nb_fan": 10} for i, n in NAMES.items()]
    api.add(f"{DEEZER}/search/artist", {"data": artists})
    api.add(f"{DEEZER}/artist/1/related", {"data": artists[1:]})
    for i in NAMES:
        api.add(f"{DEEZER}/artist/{i}/albums", {"data": []})
        api.add(f"{DEEZER}/artist/{i}/top", {"data": [track(i, n) for n in range(20)]})
        for n in range(20):
            api.add(f"{DEEZER}/track/{i * 1000 + n}", details(i * 1000 + n))
    return api


def artists_of(result):
    return [line.split(" - ")[0] for line in result["tracks"]]


async def test_similar_artists_are_added_and_alternate(catalog):
    result = await playlist.build(artists=["alpha"], duration_minutes=120)

    assert result["track_count"] == 30
    assert result["duration"] == "2:00:00"
    # The artist asked for has twice as many tracks as each similar one.
    assert result["tracks_per_artist"] == {
        "Alpha": 12, "Bravo": 6, "Charlie": 6, "Delta": 6
    }  # fmt: skip
    assert all(a != b for a, b in pairwise(artists_of(result)))
    assert result["tracks"][0] == "Alpha - Song 0 (4:00)"


@pytest.fixture
def homonyms(catalog):
    """Bravo and Charlie are both called Bravo by MusicBrainz, and so is another one."""
    mb = "https://musicbrainz.org/ws/2"
    ids = {i: f"00000000-0000-0000-0000-{i:012}" for i in (2, 3, 5)}
    descriptions = {2: "Swedish pop band", 3: "black metal band", 5: "jazz trio"}
    artists = [
        {"id": ids[i], "name": NAMES.get(i, "Bravo"), "disambiguation": d,
         "aliases": [{"name": "Bravo"}]}
        for i, d in descriptions.items()
    ]  # fmt: skip
    catalog._routes[f"{mb}/artist"].clear()
    catalog.add(f"{mb}/artist", {"count": 3, "offset": 0, "artists": artists})
    for i, artist in zip(ids, artists, strict=True):
        page = {"resource": f"https://www.deezer.com/artist/{i}"}
        links = [{"type": "free streaming", "url": page}] if i in NAMES else []
        catalog.add(f"{mb}/artist/{ids[i]}", artist | {"relations": links})
        if i in NAMES:
            data = {"id": i, "name": NAMES[i], "nb_fan": 10}
            catalog.add(f"{DEEZER}/artist/{i}", data)
    catalog.add(f"{mb}/release-group", {"release-groups": []})
    return catalog


@pytest.mark.parametrize(
    ("choice", "expected"),
    [
        ({"artists": ["Bravo"]}, {"Bravo": 16}),
        ({"artists": ["Bravo (metal)"]}, {"Charlie": 16}),
        # The one already chosen, not one more artist.
        ({"artists": ["Bravo (metal)"], "favorites": ["Bravo"]}, {"Charlie": 16}),
        (
            {
                "artists": ["Alpha", "Bravo (metal)", "Bravo (pop)"],
                "favorites": ["Bravo (metal)"],
            },
            {"Charlie": 8, "Alpha": 4, "Bravo": 4},
        ),
        ({"artists": ["Bravo"], "exclude": ["Bravo (metal)"]}, {"Bravo": 16}),
    ],
)
async def test_a_homonym_is_chosen(homonyms, choice, expected):
    result = await playlist.build(**choice, similar=0, duration_minutes=64)

    assert result["tracks_per_artist"] == expected


async def test_the_other_homonyms_are_not_similar_artists(homonyms):
    related = [{"id": i, "name": NAMES[i], "nb_fan": 10} for i in (1, 2, 4)]
    homonyms.add(f"{DEEZER}/artist/3/related", {"data": related})
    homonyms.add("https://labs.api.listenbrainz.org/similar-artists/json", [])

    result = await playlist.build(artists=["Bravo (metal)"], duration_minutes=60)

    assert set(result["tracks_per_artist"]) == {"Charlie", "Alpha", "Delta"}


async def test_a_homonym_that_cannot_be_chosen_is_not_replaced(homonyms):
    names = ["Alpha", "Bravo (polka)", "Bravo (jazz)"]

    result = await playlist.build(artists=names, similar=0, duration_minutes=60)

    assert set(result["tracks_per_artist"]) == {"Alpha"}
    unknown, without_page = result["not_found"]
    assert unknown["name"] == "Bravo (polka)"
    assert "Bravo (jazz trio)" in unknown["did_you_mean"]
    assert "no page of its own" in without_page["error"]


async def test_the_list_of_artists_can_be_final(catalog):
    result = await playlist.build(
        artists=["Alpha", "Bravo", "Charlie"],
        duration_minutes=64,
        similar=0,
        favorites=["charlie"],
    )

    assert result["tracks_per_artist"] == {"Charlie": 8, "Alpha": 4, "Bravo": 4}
    assert not [u for u in catalog.urls() if u.endswith("/related")]


async def test_excluded_artists(catalog):
    result = await playlist.build(
        artists=["Alpha", "Bravo"], duration_minutes=60, exclude=["BRAVO", "Delta"]
    )

    assert set(artists_of(result)) == {"Alpha", "Charlie"}
    with pytest.raises(ValueError, match="excluded"):
        await playlist.build(artists=["Alpha"], exclude=["alpha"])


async def test_unwanted_tracks_are_skipped(api):
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 1, "name": "Alpha"}]})
    api.add(f"{DEEZER}/artist/1/top", {"data": [
        track(1, 1, "Hit (2026 Ver)"),
        track(1, 2, "Hit"),
        track(1, 3, "Other (Live at Home)"),
        track(1, 4, "Other - Remix"),
        track(1, 5, "Encore", album={"id": 2, "title": "Live in Paris"}),
        track(1, 6, "Blocked", readable=False),
        track(1, 7, "Interlude", duration=30),
        track(1, 8, "Concert", duration=3000),
        track(1, 9, "Guest", artist={"id": 2, "name": "Bravo"}),
        track(1, 10, "Live Forever"),
        track(1, 11, "Classic (Album Version)"),
        track(1, 12, "Santa Claus Is Coming to Town"),
        track(1, 13, "Snow", album={"id": 3, "title": "Alpha Christmas"}),
        track(1, 14, "Third (DJ Zed Edit)"),
        track(1, 15, "Fourth (Radio Edit)"),
        track(1, 16, "Santa Baby", album={"id": 4, "title": "Joy to the World"}),
    ]})  # fmt: skip

    result = await playlist.build(
        artists=["Alpha"], duration_minutes=60, similar=0, save=False
    )

    assert result["tracks"] == [
        "Alpha - Hit (2026 Ver) (4:00)",
        "Alpha - Live Forever (4:00)",
        "Alpha - Classic (Album Version) (4:00)",
        "Alpha - Fourth (Radio Edit) (4:00)",
    ]
    assert "Not enough tracks" in result["notes"][0]
    assert "file" not in result


async def test_the_duration_is_as_close_as_possible():
    def total(target, *durations):
        pool = [track(1, n, duration=d) for n, d in enumerate(durations)]
        return sum(t["duration"] for t in playlist._arrange([(1, pool)], target))

    assert total(600, 250, 250, 250) == 500  # 100 s short rather than 150 s over
    assert total(700, 250, 250, 250) == 750
    assert total(60, 250) == 250  # never empty


async def test_the_file_can_be_imported(catalog):
    result = await playlist.build(
        artists=["Alpha"], duration_minutes=20, name="Été / J-Rock"
    )

    path = Path(result["file"])
    assert path.parent == Path(settings.playlist_dir)
    assert path.name == "Été J-Rock.csv"
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert len(rows) == result["track_count"] == 5
    assert rows[0] == {
        "title": "Song 0",
        "artist": "Alpha",
        "album": "Album",
        "isrc": "FRZ032001000",
        "duration": "4:00",
        "deezer_url": "https://www.deezer.com/track/1000",
    }


@pytest.mark.parametrize("name", ["../../evil", "/etc/evil", "..", ".hidden", "\0"])
async def test_the_file_stays_in_its_folder(catalog, name):
    result = await playlist.build(artists=["Alpha"], duration_minutes=10, name=name)

    path = Path(result["file"])
    assert path.parent == Path(settings.playlist_dir)
    assert not path.name.startswith(".")


async def test_an_existing_file_is_kept(catalog):
    first = await playlist.build(artists=["Alpha"], duration_minutes=10, name="Mix")
    before = Path(first["file"]).read_bytes()
    second = await playlist.build(
        artists=["Bravo"], duration_minutes=20, name="Mix", similar=0
    )

    assert Path(second["file"]).name == "Mix (2).csv"
    assert Path(first["file"]).read_bytes() == before


async def test_a_failed_write_does_not_lose_the_playlist(
    catalog, monkeypatch, tmp_path
):
    (tmp_path / "file").write_text("")
    monkeypatch.setattr(settings, "playlist_dir", str(tmp_path / "file"))

    result = await playlist.build(artists=["Alpha"], duration_minutes=10)

    assert result["tracks"]
    assert "could not be written" in result["notes"][0]


async def test_a_link_to_import_the_playlist(catalog):
    catalog.add(SOUNDIIZ, {"status": "success", "shareUrl": f"{SOUNDIIZ}/abc"})

    result = await playlist.build(
        artists=["Alpha"], duration_minutes=10, name="Mix", save=False, import_to="any"
    )

    assert result["import_links"] == [f"{SOUNDIIZ}/abc"]
    assert "file" not in result
    sent = json.loads(catalog.requests[-1].content)
    assert sent["title"] == "Mix"
    assert len(sent["tracklist"]) == result["track_count"]
    assert sent["tracklist"][0] == {
        "title": "Song 0",
        "artists": ["Alpha"],
        "album": "Album",
        "isrc": "FRZ032001000",
    }


async def test_nothing_is_sent_unless_asked(catalog):
    result = await playlist.build(artists=["Alpha"], duration_minutes=10)

    assert "import_links" not in result
    assert SOUNDIIZ not in catalog.urls()


async def test_a_failed_import_does_not_lose_the_playlist(catalog):
    catalog.add(SOUNDIIZ, status=503)

    result = await playlist.build(
        artists=["Alpha"], duration_minutes=10, import_to="Deezer"
    )

    assert Path(result["file"]).exists()
    assert "import_links" not in result
    assert "No import link: Soundiiz is unavailable" in result["notes"][0]


async def test_unknown_artists_are_reported(catalog):
    result = await playlist.build(
        artists=["Alpha", "Brav"], duration_minutes=20, similar=0
    )
    unknown = await playlist.build(
        artists=["Alpha", "Zzz"], duration_minutes=20, similar=0
    )

    assert "Bravo" in result["tracks_per_artist"]  # close enough
    assert unknown["not_found"] == [{"name": "Zzz"}]
    with pytest.raises(NotFoundError, match="Zzz"):
        await playlist.build(artists=["Zzz"])
    with pytest.raises(ValueError, match="at least one"):
        await playlist.build(artists=[" "])


async def test_partial_failures_are_tolerated(api):
    artists = [{"id": i, "name": n} for i, n in NAMES.items()]
    api.add(f"{DEEZER}/search/artist", {"data": artists})
    api.add(f"{DEEZER}/artist/1/related", status=503)
    api.add(f"{DEEZER}/artist/1/top", {"data": [track(1, n) for n in range(5)]})
    api.add(f"{DEEZER}/artist/2/top", status=503)
    api.add("*", status=503)  # details of the tracks, hence the ISRCs

    result = await playlist.build(
        artists=["Alpha", "Bravo"], duration_minutes=10, similar=0
    )

    assert result["tracks_per_artist"] == {"Alpha": 2}
    assert ",Album,,4:00," in Path(result["file"]).read_text()
    with pytest.raises(UpstreamUnavailableError):
        await playlist.build(artists=["Bravo"], duration_minutes=10, similar=0)


# --- Tracks asked for by name ---


@pytest.fixture
def songs(api):
    api.add(ITUNES, itunes_answer())
    api.add(f"{DEEZER}/search/track", {"data": [
        track(1, 1, "First", isrc=isrc(1001)),
        track(2, 1, "Second", isrc=isrc(2001)),
        track(3, 1, "Third", isrc=isrc(3001), readable=False),
        track(4, 1, "Fourth", isrc=isrc(4001), readable=False),
        track(4, 2, "Fourth", isrc=isrc(4002)),
    ]})  # fmt: skip
    return api


async def test_tracks_keep_their_order(songs):
    result = await playlist.build(
        tracks=["Bravo – Second", "alpha - first", "Fourth", "Bravo - Second"]
    )

    assert result["tracks"] == [
        "Bravo - Second (4:00)",
        "Alpha - First (4:00)",
        "Delta - Fourth (4:00)",
    ]
    rows = list(csv.DictReader(Path(result["file"]).open(encoding="utf-8")))
    # The version that can be played is preferred.
    assert [r["isrc"] for r in rows] == [isrc(2001), isrc(1001), isrc(4002)]
    assert set(songs.urls()) == {f"{DEEZER}/search/track"}  # nothing superfluous


async def test_tracks_that_cannot_be_added_are_reported(songs):
    result = await playlist.build(
        tracks=["Alpha - First", "Alpha - Nothing Alike", "Charlie - Third"]
    )

    assert result["track_count"] == 1
    assert result["not_found"] == [
        {"name": "Alpha - Nothing Alike", "did_you_mean": ["First by Alpha"]},
        {
            "name": "Charlie - Third",
            "error": "Not available on Deezer in this country",
        },
    ]
    with pytest.raises(NotFoundError, match="Did you mean: First by Alpha"):
        await playlist.build(tracks=["Alpha - Nothing Alike"])


def recording(title, artist):
    return {"recording_name": title, "artist_credit_name": artist}


async def missing(text):
    """What is said of a track that is not found, next to one that is."""
    result = await playlist.build(tracks=["Bravo - Known", text], save=False)
    assert result["tracks"] == ["Bravo - Known (4:00)"]
    return result["not_found"][0]


async def test_a_song_spelt_in_two_ways_is_used_once(api):
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 1, "name": "Alpha"}]})
    api.add(f"{DEEZER}/artist/1/top", sample(
        track(1, 1, "9PM", rank=5), track(1, 2, "9 Pm (Till I Come)", rank=9),
        track(1, 3, "Don't Stop"), track(1, 4, "Dont Stop"), track(1, 5, "Don't"),
        track(1, 6, "9 PM - Till I Come"),
    ))  # fmt: skip
    api.add(f"{DEEZER}/search/track", {"data": []})

    result = await playlist.build(artists=["Alpha"], similar=0, save=False)

    assert result["tracks"] == [
        "Alpha - 9 Pm (Till I Come) (4:00)",
        "Alpha - Don't Stop (4:00)",
        "Alpha - Don't (4:00)",
    ]


async def test_a_named_song_is_not_added_again_under_another_spelling(api):
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 1, "name": "Alpha"}]})
    api.add(f"{DEEZER}/artist/1/top", sample(
        track(1, 2, "9PM (Till I Come)"), track(1, 3, "Other"),
    ))  # fmt: skip
    api.add(f"{DEEZER}/search/track", sample(track(1, 1, "9 PM - Till I Come")))

    result = await playlist.build(
        tracks=["Alpha - 9 PM - Till I Come"], artists=["Alpha"], similar=0, save=False
    )

    assert result["tracks"] == [
        "Alpha - 9 PM - Till I Come (4:00)",
        "Alpha - Other (4:00)",
    ]


@pytest.fixture
def search(api, monkeypatch):
    """Answers of Deezer by query; it finds nothing else."""
    answers = {'artist:"Bravo" track:"Known"': [track(2, 1, "Known")]}

    def reply(request):
        if request.url.path != "/search/track":
            return api(request)
        api.requests.append(request)
        found = answers.get(request.url.params["q"], [])
        return httpx.Response(200, json={"data": found})

    transport = httpx.MockTransport(reply)
    monkeypatch.setattr(
        http, "_build_client", lambda: httpx.AsyncClient(transport=transport)
    )
    return answers


KINO = {"id": 1, "name": "Кино"}


async def test_a_transcription_is_suggested(api, search):
    search["Gruppa krovi"] = [
        track(3, 1, "Gruppa krovi"),
        track(1, 1, "Группа крови", artist=KINO),
    ]
    api.add(LISTENBRAINZ, [])
    # A homonym, whose songs would be misleading.
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 4, "name": "Kino"}]})
    api.add(f"{DEEZER}/artist/4/top", sample(track(4, 1, "Other")))

    assert await missing("Kino - Gruppa krovi") == {
        "name": "Kino - Gruppa krovi",
        "did_you_mean": ["Группа крови by Кино", "Gruppa krovi by Charlie"],
    }


async def test_listenbrainz_knows_other_transcriptions(api, search):
    api.add(LISTENBRAINZ, [
        recording("Искала", "Zемфира"), recording("Искала", "Someone Else"),
        recording("Iskala", "Zemfira"),
    ])  # fmt: skip
    api.add(f"{DEEZER}/search/artist", {"data": []})
    search["Искала"] = [
        track(2, 5, "Искала"),
        track(1, 1, "ИСКАЛА", artist={"id": 1, "name": "Земфира"}),
    ]

    assert (await missing("Zemfira - Iskala"))["did_you_mean"] == ["ИСКАЛА by Земфира"]


async def test_the_songs_of_an_artist_are_listed(api, search):
    """First those that may be a transcription, which no service may know."""
    api.add(LISTENBRAINZ, [recording("Gekkouka", "Alpha")])
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 1, "name": "Alpha"}]})
    api.add(f"{DEEZER}/artist/1/top", sample(
        track(1, 1, "Shining ray"), track(1, 2, "月光花"), track(1, 3, "Wild Fang"),
        track(1, 4, "月光花 (Live)"), track(1, 5, "心の行方"),
        *(track(1, n) for n in range(6, 20)),
    ))  # fmt: skip

    songs = (await missing("Alpha - Gekkouka"))["songs_of_artist"]

    assert songs[:4] == ["月光花", "心の行方", "Shining ray", "Wild Fang"]
    assert len(songs) == 10
    with pytest.raises(NotFoundError, match="Songs of this artist: 月光花; "):
        await playlist.build(tracks=["Alpha - Gekkouka"])


async def test_an_artist_and_a_title_the_wrong_way_round(songs):
    result = await playlist.build(
        tracks=["Alpha - First", "Second - Bravo"], save=False
    )

    assert result["not_found"][0]["did_you_mean"] == ["Second by Bravo"]
    # There is a suggestion: no need to look further.
    assert set(songs.urls()) == {f"{DEEZER}/search/track"}


async def test_suggestions_are_optional(api, search):
    api.add("*", status=503)

    assert await missing("Alpha - Nothing") == {"name": "Alpha - Nothing"}


def on_album(artist_id, number, title, rank, **extra):
    """A track in the list of an album, which does not tell the album."""
    item = track(artist_id, number, title, rank=rank, isrc=isrc(number), **extra)
    del item["album"]
    return item


@pytest.fixture
def albums(api):
    """An album of Alpha, and one of Bravo."""
    api.add(f"{DEEZER}/search/album", {"data": [
        {"id": 10, "title": "Debut", "artist": {"id": 1, "name": "Alpha"}},
        {"id": 20, "title": "Second", "artist": {"id": 2, "name": "Bravo"}},
    ]})  # fmt: skip
    api.add(f"{DEEZER}/album/10/tracks", {"data": [
        on_album(1, 1, "Opening", 900, duration=40),
        on_album(1, 2, "Known", 500),
        on_album(1, 3, "Hit", 800),
        on_album(1, 4, "Hit (Someone Remix)", 950),
        on_album(1, 5, "Blocked", 990, readable=False),
        on_album(1, 6, "Rare", 100),
    ]})  # fmt: skip
    api.add(f"{DEEZER}/album/20/tracks", {"data": [
        on_album(2, 7, "Suite", 300, duration=1500), on_album(2, 8, "Short", 200)
    ]})  # fmt: skip
    return api


async def test_the_popular_tracks_of_albums(albums):
    result = await playlist.build(albums=["Bravo - Second", "Alpha - Debut"])

    assert result["tracks"] == [
        "Bravo - Suite (25:00)",
        "Bravo - Short (4:00)",
        "Alpha - Hit (4:00)",
        "Alpha - Known (4:00)",
    ]
    rows = list(csv.DictReader(Path(result["file"]).open(encoding="utf-8")))
    assert [r["album"] for r in rows] == ["Second", "Second", "Debut", "Debut"]
    assert rows[2]["isrc"] == isrc(3)
    assert len(albums.requests) == 4  # two for each album


async def test_the_most_popular_copy_of_an_album(albums):
    """Deezer has some albums twice, and hardly anyone listens to one of them."""
    albums._routes[f"{DEEZER}/search/album"].clear()
    copy = {"title": "Debut", "artist": {"id": 1, "name": "Alpha"}}
    albums.add(f"{DEEZER}/search/album", {"data": [
        copy | {"id": 11}, copy | {"id": 10}, copy | {"id": 12}
    ]})  # fmt: skip
    rare = [on_album(1, 9, "Known", 90), on_album(1, 10, "Hit", 80)]
    albums.add(f"{DEEZER}/album/11/tracks", {"data": rare})
    albums.add(f"{DEEZER}/album/12/tracks", status=404)

    result = await playlist.build(albums=["Alpha - Debut"], tracks_per_album=1)

    assert result["tracks"] == ["Alpha - Hit (4:00)"]


async def test_the_number_of_tracks_of_each_album(albums):
    one = await playlist.build(albums=["Alpha - Debut"], tracks_per_album=1)
    every = await playlist.build(albums=["Alpha - Debut"], tracks_per_album=50)

    assert one["tracks"] == ["Alpha - Hit (4:00)"]
    # The interlude comes last, and the remix is the same song as the hit.
    assert [t.split(" (")[0] for t in every["tracks"]] == [
        "Alpha - Hit", "Alpha - Known", "Alpha - Rare", "Alpha - Opening"
    ]  # fmt: skip


@pytest.mark.parametrize(
    "line", ["1. Alpha - Debut", "12) Alpha - Debut", "Alpha - Debut (1997) (58.20)"]
)
async def test_albums_may_come_from_a_chart(albums, line):
    await playlist.build(albums=[line])

    assert albums.requests[0].url.params["q"] == "Alpha Debut"


@pytest.mark.parametrize(
    "line", ["Alpha - Alpha (2016)", "3. Alpha - Alpha (2016) (7.38)", "Alpha - Alpha"]
)
async def test_the_year_chooses_between_albums_of_the_same_name(api, line):
    artist = {"artist": {"id": 1, "name": "Alpha"}}
    api.add(f"{DEEZER}/search/album", {"data": [
        artist | {"id": 10, "title": "Alpha"}, artist | {"id": 11, "title": "Alpha (2)"}
    ]})  # fmt: skip
    for i, year, title in ((10, 1999, "Old"), (11, 2016, "New")):
        api.add(f"{DEEZER}/album/{i}", {"id": i, "release_date": f"{year}-09-14"})
        api.add(f"{DEEZER}/album/{i}/tracks", {"data": [on_album(1, i, title, 50)]})

    result = await playlist.build(albums=[line], save=False)

    expected = "New" if "2016" in line else "Old"
    assert result["tracks"] == [f"Alpha - {expected} (4:00)"]


async def test_albums_do_not_repeat_the_tracks(albums):
    albums.add(f"{DEEZER}/search/track", {"data": [track(1, 50, "Hit", isrc=isrc(50))]})

    result = await playlist.build(tracks=["Alpha - Hit"], albums=["Alpha - Debut"])

    assert [t.split(" (")[0] for t in result["tracks"]] == [
        "Alpha - Hit", "Alpha - Known", "Alpha - Rare"
    ]  # fmt: skip


async def test_albums_that_are_not_found_are_reported(albums):
    result = await playlist.build(albums=["Alpha - Debut", "Charlie - Debut"])

    assert result["track_count"] == 2
    assert result["not_found"] == [
        {"name": "Charlie - Debut", "did_you_mean": ["Debut by Alpha"]}
    ]
    with pytest.raises(NotFoundError, match="Charlie - Debut"):
        await playlist.build(albums=["Charlie - Debut"])
    with pytest.raises(ValueError, match="at most 100 albums"):
        await playlist.build(albums=[f"Alpha - {i}" for i in range(101)])


async def test_an_album_without_any_playable_track(albums):
    albums._routes[f"{DEEZER}/album/20/tracks"] = []
    blocked = on_album(2, 7, "Suite", 300, readable=False)
    albums.add(f"{DEEZER}/album/20/tracks", {"data": [blocked]})

    result = await playlist.build(albums=["Alpha - Debut", "Bravo - Second"])

    assert "country" in result["not_found"][0]["error"]


async def test_artists_complete_the_tracks(catalog):
    catalog.add(
        f"{DEEZER}/search/track",
        {
            "data": [
                track(1, 0, isrc=isrc(1000)),
                track(2, 50, "Rarity", isrc=isrc(2050)),
            ]
        },
    )

    result = await playlist.build(
        tracks=["Bravo - Rarity", "Alpha - Song 0"],
        artists=["Alpha"],
        similar=0,
        duration_minutes=20,
    )

    assert result["tracks"] == [
        "Bravo - Rarity (4:00)",
        "Alpha - Song 0 (4:00)",
        "Alpha - Song 1 (4:00)",
        "Alpha - Song 2 (4:00)",
        "Alpha - Song 3 (4:00)",
    ]


async def test_spare_tracks_are_left_out(songs):
    names = ["Alpha - First", "Bravo - Second", "Delta - Fourth"]

    everything = await playlist.build(tracks=names, save=False)
    limited = await playlist.build(tracks=names, duration_minutes=10, save=False)

    assert everything["track_count"] == 3
    assert "left_out" not in everything
    assert limited["tracks"] == ["Alpha - First (4:00)", "Bravo - Second (4:00)"]
    assert limited["left_out"] == ["Delta - Fourth (4:00)"]


async def test_tracks_out_of_the_period_are_left_out_first(songs):
    for i in (1001, 2001, 4002):
        songs.add(f"{DEEZER}/track/{i}", details(i))
    songs.add(MB, mb_answer({1001: 1980, 2001: 2020, 4002: 2020}))

    result = await playlist.build(
        tracks=["Alpha - First", "Bravo - Second", "Delta - Fourth"],
        since=2006,
        duration_minutes=10,
    )

    assert result["tracks"] == [
        "Bravo - Second (4:00, 2020)",
        "Delta - Fourth (4:00, 2020)",
    ]
    assert result["left_out"] == ["Alpha - First (4:00, 1980)"]
    assert "outside_period" not in result


async def test_invalid_requests(api):
    with pytest.raises(ValueError, match="at least one"):
        await playlist.build()
    with pytest.raises(ValueError, match="at most 200"):
        await playlist.build(tracks=[f"A - {n}" for n in range(201)])
    with pytest.raises(ValueError, match="later"):
        await playlist.build(artists=["Alpha"], since=2020, until=2010)
    api.assert_not_called()


# --- Period ---


async def test_tracks_out_of_the_period_are_replaced(catalog):
    old = dict.fromkeys(range(1000, 1015), 1985)  # reissued in 2020 on Deezer
    catalog.add(MB, mb_answer(old))

    result = await playlist.build(
        artists=["Alpha"], similar=0, duration_minutes=16, since=2006
    )

    assert result["tracks"] == [f"Alpha - Song {n} (4:00, 2020)" for n in range(15, 19)]
    assert "outside_period" not in result


async def test_old_albums_are_skipped_without_dating_their_tracks(api):
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 1, "name": "Alpha"}]})
    api.add(f"{DEEZER}/artist/1/top", {"data": [
        *(track(1, n, album={"id": 7, "title": "Old"}) for n in range(40)),
        track(1, 41, album={"id": 8, "title": "New"}),
    ]})  # fmt: skip
    api.add(f"{DEEZER}/artist/1/albums", {"data": [
        {"id": 7, "release_date": "1985-01-01"},
        {"id": 8, "release_date": "2021-01-01"},
    ]})  # fmt: skip
    api.add(f"{DEEZER}/track/1041", details(1041))
    api.add(MB, mb_answer({1041: 2020}))
    api.add(ITUNES, itunes_answer())

    result = await playlist.build(artists=["Alpha"], similar=0, since=2006)

    assert result["tracks"] == ["Alpha - Song 41 (4:00, 2020)"]
    assert len(api.requests) == 6


async def test_the_original_date_wins(songs):
    songs.add(f"{DEEZER}/track/1001", details(1001, 2020))
    songs.add(f"{DEEZER}/track/2001", details(2001, 2024))
    songs.add(MB, mb_answer({1001: 1980, 2001: 2024}))

    result = await playlist.build(
        tracks=["Alpha - First", "Bravo - Second"], since=2006
    )

    # Tracks asked for by name are kept, and it is up to the assistant to decide.
    assert result["tracks"] == [
        "Alpha - First (4:00, 1980)",
        "Bravo - Second (4:00, 2024)",
    ]
    assert result["outside_period"] == ["Alpha - First (4:00, 1980)"]


async def test_each_track_is_dated_only_once(songs):
    songs.add(f"{DEEZER}/track/1001", details(1001))
    songs.add(f"{DEEZER}/track/2001", details(2001))
    songs.add(MB, mb_answer({1001: 1980}))

    await playlist.build(tracks=["Alpha - First"], since=2006)
    await playlist.build(tracks=["Alpha - First", "Bravo - Second"], since=2006)
    await playlist.build(tracks=["Bravo - Second", "Alpha - First"], until=2006)

    queries = [r.url.params["query"] for r in songs.requests if MB in str(r.url)]
    # Tracks that MusicBrainz does not know are remembered too.
    assert queries == [f"isrc:({isrc(1001)})", f"isrc:({isrc(2001)})"]


async def test_musicbrainz_down(songs):
    songs.add(f"{DEEZER}/track/1001", details(1001, 2022))
    songs.add(MB, status=503)

    result = await playlist.build(tracks=["Alpha - First"], since=2006)

    assert result["tracks"] == ["Alpha - First (4:00, 2020)"]  # from the ISRC
    assert "MusicBrainz is unavailable" in result["notes"][0]


async def test_itunes_dates_what_musicbrainz_does_not_know(songs):
    songs.add(f"{DEEZER}/track/1001", details(1001, 2022))
    songs.add(f"{DEEZER}/track/2001", details(2001, 2020))
    songs.add(MB, mb_answer({2001: 2020}))
    songs._routes[ITUNES].clear()
    songs.add(ITUNES, itunes_answer(("Alpha", "First", 2009)))

    result = await playlist.build(
        tracks=["Alpha - First", "Bravo - Second"], since=2006
    )

    assert result["tracks"] == [
        "Alpha - First (4:00, 2009)",
        "Bravo - Second (4:00, 2020)",
    ]
    # A request for each track: not for those that MusicBrainz knows.
    assert songs.urls().count(ITUNES) == 1


async def test_itunes_is_only_asked_what_genius_does_not_know(songs, monkeypatch):
    monkeypatch.setattr(settings, "genius_access_token", "tok")
    known = {
        "title": "First",
        "primary_artist": {"name": "Alpha"},
        "release_date_components": {"year": 2009},
    }
    songs.add(
        "https://api.genius.com/search", {"response": {"hits": [{"result": known}]}}
    )
    songs.add(f"{DEEZER}/track/1001", details(1001, 2022))
    songs.add(f"{DEEZER}/track/2001", details(2001, 2022))
    songs.add(MB, status=503)
    songs._routes[ITUNES].clear()
    songs.add(ITUNES, itunes_answer(("Bravo", "Second", 2012)))

    result = await playlist.build(
        tracks=["Alpha - First", "Bravo - Second"], since=2006
    )

    assert result["tracks"] == [
        "Alpha - First (4:00, 2009)",
        "Bravo - Second (4:00, 2012)",
    ]
    asked = [r.url.params["term"] for r in songs.requests if ITUNES in str(r.url)]
    assert asked == ["Bravo Second"]


@pytest.mark.parametrize("musicbrainz_is_down", [True, False])
async def test_reissues_of_old_artists_are_not_trusted(catalog, musicbrainz_is_down):
    """An old hit reissued recently must not pass for a recent one."""
    catalog._routes[f"{DEEZER}/artist/1/albums"].clear()
    catalog.add(
        f"{DEEZER}/artist/1/albums", {"data": [{"id": 9, "release_date": "1985-01-01"}]}
    )
    if musicbrainz_is_down:
        catalog.add(MB, status=503)
    else:
        catalog.add(MB, mb_answer({}))

    result = await playlist.build(
        artists=["Alpha", "Bravo"], similar=0, duration_minutes=40, since=2006
    )

    assert set(result["tracks_per_artist"]) == {"Bravo"}
    itunes = [r.url.params["term"] for r in catalog.requests if ITUNES in str(r.url)]
    assert itunes[0].startswith("Alpha")  # the most doubtful ones come first


@pytest.fixture
def veteran(catalog):
    """Alpha has old albums: its songs cannot be used without a reliable year."""
    catalog._routes[f"{DEEZER}/artist/1/albums"].clear()
    catalog.add(
        f"{DEEZER}/artist/1/albums", {"data": [{"id": 9, "release_date": "1985-01-01"}]}
    )
    return catalog


ONE_FAILURE = 4  # attempts before MusicBrainz is considered as down


async def build_since_2006(**arguments):
    return await playlist.build(
        **{"artists": ["Alpha"], "similar": 0, "duration_minutes": 40, "save": False}
        | arguments,
        since=2006,
    )


async def test_musicbrainz_has_another_chance(veteran):
    for _ in range(ONE_FAILURE):
        veteran.add(MB, status=503)
    years = dict.fromkeys(range(1000, 1020), 2010) | {1001: 1985}
    veteran.add(MB, mb_answer(years))

    result = await build_since_2006()

    assert result["track_count"] == 10
    assert result["tracks"][0] == "Alpha - Song 0 (4:00, 2010)"
    assert not [t for t in result["tracks"] if "Song 1 " in t]
    assert "notes" not in result  # nothing is approximate any more


async def test_musicbrainz_is_still_down(veteran):
    veteran.seconds[MB] = 2
    veteran.add(MB, status=503)

    with pytest.raises(NotFoundError):
        await build_since_2006()

    assert veteran.urls().count(MB) > ONE_FAILURE
    assert veteran.elapsed < playlist.BUILD_SECONDS


async def test_no_other_chance_without_time(veteran):
    veteran.seconds[MB] = 40
    veteran.add(MB, status=503)

    with pytest.raises(NotFoundError):
        await build_since_2006()

    assert veteran.urls().count(MB) == 1


async def test_no_other_chance_when_the_playlist_is_long_enough(veteran):
    veteran.add(MB, status=503)

    result = await build_since_2006(artists=["Alpha", "Bravo"])

    assert result["tracks_per_artist"] == {"Bravo": 10}
    assert veteran.urls().count(MB) == ONE_FAILURE
    assert "MusicBrainz is unavailable" in result["notes"][0]


async def test_another_chance_after_the_named_songs(veteran):
    """MusicBrainz was down for them: no song of Alpha was even considered."""
    veteran.add(f"{DEEZER}/search/track", sample(track(2, 0)))
    for _ in range(ONE_FAILURE):
        veteran.add(MB, status=503)
    veteran.add(MB, mb_answer(dict.fromkeys(range(1000, 1020), 2010)))

    result = await build_since_2006(tracks=["Bravo - Song 0"], duration_minutes=20)

    assert result["tracks_per_artist"] == {"Alpha": 4, "Bravo": 1}
    # The year of the first song is still the one found without MusicBrainz.
    assert "MusicBrainz is unavailable" in result["notes"][0]


def genius_answer(*songs):
    """Genius songs, from (artist, title, year)."""
    return {"response": {"hits": [
        {"result": {"title": title, "primary_artist": {"name": artist},
                    "release_date_components": {"year": year}}}
        for artist, title, year in songs
    ]}}  # fmt: skip


async def test_genius_does_not_wait_for_musicbrainz(catalog, monkeypatch):
    """It is asked about all the songs of old artists anyway, and only once."""
    monkeypatch.setattr(settings, "genius_access_token", "tok")
    catalog._routes[f"{DEEZER}/artist/1/albums"] = []
    catalog.add(
        f"{DEEZER}/artist/1/albums", {"data": [{"id": 9, "release_date": "1985-01-01"}]}
    )
    catalog.add(
        GENIUS, genius_answer(*(("Alpha", f"Song {n}", 2010) for n in range(9)))
    )
    catalog.add(MB, mb_answer({1000: 2020, 2000: 2020}))

    result = await playlist.build(
        artists=["Alpha", "Bravo"], similar=0, duration_minutes=16, since=2006
    )

    assert "Alpha - Song 0 (4:00, 2010)" in result["tracks"]
    urls = catalog.urls()
    asked = [r.url.params["q"] for r in catalog.requests if GENIUS in str(r.url)]
    assert urls.index(GENIUS) < urls.index(MB)
    assert len(asked) == len(set(asked))
    assert "Bravo Song 0" not in asked  # MusicBrainz knows it


async def test_the_cache_dates_tracks_before_the_choice(catalog):
    catalog.add(MB, mb_answer({1000: 1985, 1001: 2020}))
    tracks = [track(1, n) for n in range(4)]
    await playlist._Dates(2006, None).load(tracks[:3])
    before = len(catalog.requests)

    dates = playlist._Dates(2006, None)
    await dates.recall(tracks)

    assert len(catalog.requests) == before
    # Neither MusicBrainz nor iTunes knows the third one: there is nothing to ask.
    assert dates.years == {1000: 1985, 1001: 2020, 1002: 2020}
    assert [dates.allows(t) for t in tracks] == [False, True, True, True]


async def test_the_cache_does_not_date_what_was_not_fully_checked(catalog, monkeypatch):
    """iTunes allows few requests: the next call may learn more."""
    monkeypatch.setattr(playlist.itunes, "YEARS_PER_MINUTE", 1)
    catalog.add(MB, mb_answer({}))
    tracks = [track(1, n) for n in range(2)]
    await playlist._Dates(2006, None).load(tracks)

    dates = playlist._Dates(2006, None)
    await dates.recall(tracks)

    assert len(dates.years) == 1


async def test_dating_has_a_time_limit(catalog):
    """No other round begins when the first one took all the time."""
    catalog.seconds[MB] = 42
    catalog.add(MB, mb_answer(dict.fromkeys(range(1000, 1004), 1985)))

    result = await playlist.build(
        artists=["Alpha"], similar=0, duration_minutes=16, since=2000, save=False
    )

    assert "ask again" in result["notes"][0]
    assert result["track_count"] == 2
    assert catalog.urls().count(MB) == 1


async def test_what_was_dated_in_time_is_used(catalog):
    """Requests stop at the limit, but not all is lost."""
    for n in range(20):
        catalog.seconds[f"{DEEZER}/track/{1000 + n}"] = 10

    async def build():
        return await playlist.build(
            artists=["Alpha"], similar=0, duration_minutes=40, since=2000, save=False
        )

    catalog.add(MB, mb_answer({}))
    first = await build()
    dated = [u for u in catalog.urls() if "/track/" in u]
    second = await build()

    assert 45 <= catalog.elapsed <= 100  # both of them
    assert "ask again" in first["notes"][0]
    assert first["track_count"] == len(dated) == 5
    # The second one goes further, without asking again for the same tracks.
    assert second["track_count"] > first["track_count"]
    dated = [u for u in catalog.urls() if "/track/" in u]
    assert len(dated) == len(set(dated))


async def test_a_saturated_musicbrainz_leaves_time_for_the_others(songs):
    songs.seconds[MB] = 8
    songs.add(MB, status=503)
    songs.add(f"{DEEZER}/track/1001", details(1001, 2022))
    songs._routes[ITUNES].clear()
    songs.add(ITUNES, itunes_answer(("Alpha", "First", 2009)))

    result = await playlist.build(tracks=["Alpha - First"], since=2006, save=False)

    assert result["tracks"] == ["Alpha - First (4:00, 2009)"]
    assert songs.elapsed < 45


async def test_named_tracks_that_are_not_dated_in_time(songs):
    songs.seconds[f"{DEEZER}/track/1001"] = 50
    songs.add(f"{DEEZER}/track/1001", details(1001))
    songs.add(f"{DEEZER}/track/2001", details(2001))
    songs.add(MB, mb_answer({}))

    result = await playlist.build(
        tracks=["Alpha - First", "Bravo - Second"], since=2006, save=False
    )

    assert result["track_count"] == 2
    assert "not dated yet" in result["notes"][0]


async def test_replacements_come_from_other_artists(catalog):
    old = dict.fromkeys(range(1000, 1019), 1985)  # all but the last one
    catalog.add(MB, mb_answer(old))

    result = await playlist.build(
        artists=["Alpha", "Bravo", "Charlie", "Delta"],
        similar=0,
        duration_minutes=12,
        since=2006,
    )

    assert artists_of(result) == ["Bravo", "Charlie", "Delta"]
    # A single round was enough, thanks to the tracks dated in advance.
    assert catalog.urls().count(MB) == 1


@pytest.mark.parametrize(
    ("deezer_year", "known", "code", "expected"),
    [
        (2003, 1980, "USMO18000034", 1980),  # reissue
        (2020, None, "GBAHT1901299", 2020),  # ISRC of the previous year
        (2021, None, "USQX91700278", 2017),  # reissue unknown to MusicBrainz
        (None, None, "USQX91700278", 2017),
        (2021, None, "", 2021),
        (None, None, "", None),
    ],
)
def test_original_year(deezer_year, known, code, expected):
    assert playlist._original_year(deezer_year, known, code) == expected


@pytest.mark.parametrize(
    ("code", "year"),
    [
        ("GBDUW0000053", 2000),
        ("USMO18000034", 1980),
        ("QT66P2624992", 2026),
        ("", None),
    ],
)
def test_isrc_year(code, year):
    assert playlist._isrc_year(code) == year


def test_music_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert config.music_dir() == tmp_path

    (tmp_path / "Musique").mkdir()
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config" / "user-dirs.dirs").write_text(
        'XDG_MUSIC_DIR="$HOME/Musique"\n'
    )
    assert config.music_dir() == tmp_path / "Musique"


# --- Styles ---


# Withdrawn tracks and personal files, as Deezer returns them.
NO_ID = {k: v for k, v in track(2, 9, "Personal File").items() if k != "id"}
NO_ALBUM = track(2, 8, "Withdrawn", album={"title": "Album"})


def sample(*tracks):
    return {"data": list(tracks)}


def named(playlist_id, title="Thrash Metal", user=None, nb_tracks=50):
    return {
        "id": playlist_id,
        "title": title,
        "nb_tracks": nb_tracks,
        "user": {"id": user or playlist_id},
    }


@pytest.fixture
def style(api):
    """Playlists of several people, one of whom has two."""
    api.add(f"{DEEZER}/search/playlist", {"data": [
        named(1), named(2), named(3, user=2), named(4, nb_tracks=5000),
        named(6, title="Trash Mental"), named(5),
    ]})  # fmt: skip
    api.add(f"{DEEZER}/playlist/1/tracks", sample(
        track(1, 1, "Rarity"), track(1, 2, "Hit"), track(2, 1, "Anthem"),
        track(3, 1, "Personal Taste"),
    ))  # fmt: skip
    api.add(f"{DEEZER}/playlist/2/tracks", sample(
        track(1, 2, "Hit"), track(2, 1, "Anthem"), track(4, 1, "Hit"),
        track(4, 2, "Own Song"), NO_ID, NO_ALBUM,
    ))  # fmt: skip
    api.add(f"{DEEZER}/playlist/5/tracks", sample(
        track(1, 2, "Hit"), track(4, 2, "Own Song"),
    ))  # fmt: skip
    return api


async def test_a_style_comes_from_public_playlists(style):
    result = await playlist.build(style=" thrash  metal ", save=False)

    assert result["name"] == "Playlist thrash metal"
    assert result["tracks"] == [
        "Alpha - Hit (4:00)",  # the most shared one
        "Bravo - Anthem (4:00)",
        "Delta - Own Song (4:00)",  # and not its cover of "Hit"
        "Alpha - Rarity (4:00)",
    ]
    read = [u for u in style.urls() if "/tracks" in u]
    assert read == [f"{DEEZER}/playlist/{i}/tracks" for i in (1, 2, 5)]


async def test_a_style_with_few_playlists_is_simplified(style):
    result = await playlist.build(style="Musique metal", save=False)

    assert [r.url.params["q"] for r in style.requests[:2]] == ["Musique metal", "metal"]
    assert result["track_count"] == 4
    assert result["notes"][0] == (
        'Few public playlists are named "Musique metal": "metal" was used instead'
    )


async def test_a_narrow_choice_is_reported(style):
    result = await playlist.build(style="metal", save=False)

    assert result["notes"][0] == 'Only 3 public playlists are named "metal"'


@pytest.mark.parametrize(
    ("asked", "found", "expected"),
    [
        # A name after a dash is a version too.
        ("Hit", ["Hit - Remastered 2009", "Hit (Live)"], "Hit - Remastered 2009"),
        ("Hit - Radio Edit", ["Hit (Live)", "Hit (Radio Edit)"], "Hit (Radio Edit)"),
        ("Hit (Live)", ["Hit", "Hit (Live)"], "Hit (Live)"),
        # The same song in one word or two: the request is closer to the live version.
        ("Bighit", ["Bighit (Live)", "Big Hit"], "Big Hit"),
        ("Big Hits", ["Big Hit (Live)", "Bighit"], "Bighit"),
        # But a number makes another song.
        ("Hit Pt. 1", ["Hit Pt. 1 (Live)", "Hit Pt. 2"], "Hit Pt. 1 (Live)"),
    ],
)
async def test_the_version_of_a_named_song(api, asked, found, expected):
    tracks = [track(1, i, title) for i, title in enumerate(found)]
    api.add(f"{DEEZER}/search/track", sample(*tracks))
    api.add(f"{DEEZER}/artist/1/top", {"data": []})

    result = await playlist.build(tracks=[f"Alpha - {asked}"], save=False)

    assert result["tracks"] == [f"Alpha - {expected} (4:00)"]


BAND = {"id": 9, "name": "Alpha with The Others"}


def by_band(title, rank=0):
    return track(1, 9, title, rank=rank, artist=BAND)


@pytest.mark.parametrize(
    ("alone", "band", "expected"),
    [
        (None, 100, "Alpha with The Others - Hit"),
        ("Hit (Someone Remix)", 100, "Alpha with The Others - Hit"),
        ("Hit", 190, "Alpha - Hit"),  # the exact name is safer...
        (
            "Hit",
            900,
            "Alpha with The Others - Hit",
        ),  # ... unless hardly anyone knows it
    ],
)
async def test_a_song_may_be_by_the_band_of_an_artist(api, alone, band, expected):
    tracks = [track(1, 1, alone, rank=100)] if alone else []
    tracks += [by_band("Hit", band), track(2, 1, "Hit", rank=999)]
    api.add(f"{DEEZER}/search/track", sample(*tracks))

    result = await playlist.build(tracks=["Alpha - Hit"], save=False)

    assert result["tracks"] == [f"{expected} (4:00)"]
    assert "notes" not in result


async def test_the_original_is_searched_further_than_a_remix(api):
    """The exact search of Deezer misses songs that the approximate one finds."""
    api.add(f"{DEEZER}/search/track", sample(track(1, 1, "Hit (Someone Remix)")))
    api.add(f"{DEEZER}/search/track", sample(track(1, 2, "Hit")))

    result = await playlist.build(tracks=["Alpha - Hit"], save=False)

    assert result["tracks"] == ["Alpha - Hit (4:00)"]


async def test_the_original_is_a_popular_track_that_the_search_ignores(api):
    """Deezer only finds the other version of some recent songs."""
    api.add(f"{DEEZER}/search/track", sample(track(1, 1, "Hit (Live)")))
    popular = [track(1, 3, "Other Song"), track(1, 2, "Hit")]
    api.add(f"{DEEZER}/artist/1/top", {"data": popular})

    result = await playlist.build(tracks=["Alpha - Hit"], save=False)
    live = await playlist.build(tracks=["Alpha - Hit (Live)"], save=False)

    assert result["tracks"] == ["Alpha - Hit (4:00)"]
    assert "notes" not in result
    assert live["tracks"] == ["Alpha - Hit (Live) (4:00)"]


async def test_another_version_is_kept_when_deezer_is_busy(api):
    api.add(f"{DEEZER}/search/track", sample(track(1, 1, "Hit (Live)")))
    api.add(f"{DEEZER}/artist/1/top", status=503)

    result = await playlist.build(tracks=["Alpha - Hit"], save=False)

    assert result["tracks"] == ["Alpha - Hit (Live) (4:00)"]


async def test_a_song_that_deezer_only_finds_without_its_guest(api):
    """Deezer finds nothing with "(feat. Someone)" in the search, for some songs."""
    api.add(f"{DEEZER}/search/track", sample())
    api.add(f"{DEEZER}/search/track", sample())
    api.add(f"{DEEZER}/search/track", sample(track(1, 1, "Hit")))

    result = await playlist.build(tracks=["Alpha - Hit (feat. Beta)"], save=False)

    assert result["tracks"] == ["Alpha - Hit (4:00)"]
    assert "notes" not in result
    assert [r.url.params["q"] for r in api.requests if "/search/" in str(r.url)] == [
        'artist:"Alpha" track:"Hit (feat. Beta)"',
        "Alpha Hit (feat. Beta)",
        "Alpha Hit",
    ]


async def test_the_song_of_someone_with_a_similar_name(api):
    """ "Star" by Tena is not "STAR!" by YENA."""
    other = track(1, 1, "STAR!") | {"artist": {"id": 1, "name": "YENA"}}
    api.add(f"{DEEZER}/search/track", sample(other))

    with pytest.raises(NotFoundError, match="Did you mean: STAR! by YENA"):
        await playlist.build(tracks=["Tena - Star"], save=False)


async def test_another_version_is_reported(api):
    api.add(f"{DEEZER}/artist/1/top", {"data": []})
    api.add(f"{DEEZER}/search/track", sample(
        track(1, 1, "Hit (Someone Remix)"), track(1, 2, "Anthem (Live)"),
    ))  # fmt: skip

    result = await playlist.build(
        tracks=["Alpha - Hit", "Alpha - Anthem (Live)"], save=False
    )

    assert result["track_count"] == 2
    assert result["notes"] == [
        "The usual version was not found, another one is used:"
        " Alpha - Hit (Someone Remix)"
    ]


@pytest.mark.parametrize(
    ("fans", "band_fans", "expected"),
    [
        (None, 5, BAND["name"]),
        (1000, 90_000, "Alpha"),
        (1000, 900_000, BAND["name"]),
    ],
)
async def test_the_band_of_an_artist(api, fans, band_fans, expected):
    artists = [BAND | {"nb_fan": band_fans}]
    if fans:
        artists.append({"id": 1, "name": "Alpha", "nb_fan": fans})
    api.add(f"{DEEZER}/search/artist", {"data": artists})
    api.add(f"{DEEZER}/artist/9/top", sample(by_band("Hit")))
    api.add(f"{DEEZER}/artist/1/top", sample(track(1, 1, "Hit")))

    result = await playlist.build(artists=["Alpha"], similar=0, save=False)

    assert result["tracks"] == [f"{expected} - Hit (4:00)"]


async def test_copies_are_not_picked_or_suggested(api):
    copy = track(2, 1, "Hit Originally Performed By Alpha")
    api.add(f"{DEEZER}/search/track", sample(copy, track(2, 2, "Hit Parade")))
    api.add(f"{DEEZER}/search/playlist", {"data": [named(1), named(2)]})
    for i in (1, 2):
        api.add(f"{DEEZER}/playlist/{i}/tracks", sample(copy, track(1, 1, "Anthem")))

    result = await playlist.build(style="metal", tracks=["Alpha - Hit"], save=False)

    assert result["tracks"] == ["Alpha - Anthem (4:00)"]
    assert result["not_found"][0]["did_you_mean"] == ["Hit Parade by Bravo"]


async def test_the_popular_version_of_an_artist_is_kept(api):
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 1, "name": "Alpha"}]})
    api.add(f"{DEEZER}/artist/1/top", sample(
        track(1, 1, "Hit (Extended Mix)", rank=900),
        track(1, 2, "Anthem", rank=800),
        track(1, 3, "Hit", rank=700),
    ))  # fmt: skip

    result = await playlist.build(artists=["Alpha"], similar=0, save=False)

    assert result["tracks"] == ["Alpha - Hit (4:00)", "Alpha - Anthem (4:00)"]


async def test_a_song_is_not_repeated_with_another_year(api):
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 1, "name": "Alpha"}]})
    api.add(f"{DEEZER}/artist/1/top", sample(
        track(1, 1, "Hit 2005 (Someone 2005 Radio Mix)", rank=900),
        track(1, 2, "Anthem", rank=800),
        track(1, 3, "Hit", rank=700),
        track(1, 4, "Hit 2010 (Someone Revixed)", rank=600),
        track(1, 5, "Hit - Remastered 2009", rank=500),
        track(1, 6, "1999", rank=400),
        track(1, 7, "2000", rank=300),
    ))  # fmt: skip

    result = await playlist.build(artists=["Alpha"], similar=0, save=False)

    assert result["tracks"] == [
        "Alpha - Hit (4:00)",
        "Alpha - Anthem (4:00)",
        "Alpha - 1999 (4:00)",
        "Alpha - 2000 (4:00)",
    ]


async def test_an_extended_mix_that_does_not_say_so_is_replaced(api):
    long = track(1, 1, "Hit", duration=480, rank=900)
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 1, "name": "Alpha"}]})
    api.add(f"{DEEZER}/artist/1/top", sample(long))
    api.add(
        f"{DEEZER}/search/track",
        sample(long, track(1, 2, "Hit", duration=240, rank=700)),
    )

    by_artist = await playlist.build(artists=["Alpha"], similar=0, save=False)
    by_name = await playlist.build(tracks=["Alpha - Hit"], save=False)

    assert by_artist["tracks"] == by_name["tracks"] == ["Alpha - Hit (4:00)"]


async def test_unusual_versions_are_replaced(api):
    """The remix that playlists have gives way to the version people know."""
    remix = track(1, 1, "Hit (Someone Club Mix)", duration=420, rank=900)
    api.add(f"{DEEZER}/search/playlist", {"data": [named(1), named(2)]})
    api.add(f"{DEEZER}/playlist/1/tracks", sample(remix, track(2, 1, "Anthem")))
    api.add(f"{DEEZER}/playlist/2/tracks", sample(remix, track(2, 1, "Anthem")))
    api.add(f"{DEEZER}/search/track", sample(
        remix,
        track(1, 2, "Hit", duration=400, rank=500),
        track(1, 3, "Hit (Radio Edit)", duration=200, rank=600),
        track(1, 4, "Hit (Live)", duration=200, rank=999),
    ))  # fmt: skip

    result = await playlist.build(style="metal", save=False)

    assert result["tracks"] == [
        "Alpha - Hit (Radio Edit) (3:20)",
        "Bravo - Anthem (4:00)",
    ]
    assert api.urls().count(f"{DEEZER}/search/track") == 1  # not for "Anthem"


async def test_a_censored_song_of_an_artist_is_replaced(api):
    censored = track(1, 1, "Hit", rank=900, explicit_content_lyrics=3)
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 1, "name": "Alpha"}]})
    api.add(f"{DEEZER}/artist/1/top", {"data": [censored, track(1, 5, "Other")]})
    original = track(1, 2, "Hit", duration=250, rank=100, explicit_content_lyrics=1)
    api.add(f"{DEEZER}/search/track", sample(censored, original))

    result = await playlist.build(artists=["Alpha"], similar=0, save=False)

    assert result["tracks"] == ["Alpha - Hit (4:10)", "Alpha - Other (4:00)"]
    assert api.urls().count(f"{DEEZER}/search/track") == 1  # not for "Other"


async def test_an_old_song_does_not_take_the_date_of_its_remix(api):
    """Replacing a recent remix by the original must not hide that it is old."""
    remix = track(1, 1, "Hit (Someone Mix)")
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 1, "name": "Alpha"}]})
    api.add(f"{DEEZER}/artist/1/albums", {"data": []})
    api.add(f"{DEEZER}/artist/1/top", {"data": [remix, track(1, 5, "Recent")]})
    api.add(f"{DEEZER}/search/track", sample(track(1, 2, "Hit")))
    for i, year in ((1001, 2020), (1002, 1980), (1005, 2020)):
        api.add(f"{DEEZER}/track/{i}", details(i, year))
    api.add(MB, mb_answer({1001: 2020, 1005: 2020, 1002: 1980}))
    api.add(ITUNES, itunes_answer())

    result = await playlist.build(artists=["Alpha"], similar=0, since=2006, save=False)

    assert result["tracks"] == ["Alpha - Recent (4:00, 2020)"]


async def test_a_style_is_remembered(style):
    await playlist.build(style="metal", save=False)
    count = len(style.requests)
    await playlist.build(style="metal", exclude=["Alpha"], save=False)

    assert len(style.requests) == count


async def test_a_style_completes_the_artists(catalog, style):
    result = await playlist.build(
        artists=["Alpha"], style="metal", duration_minutes=32, exclude=["Delta"]
    )

    # No similar artist, since the style gives the others.
    assert result["tracks_per_artist"] == {"Alpha": 7, "Bravo": 1}


async def test_an_unknown_style(api, songs):
    api.add(f"{DEEZER}/search/playlist", {"data": []})

    result = await playlist.build(style="zzz", tracks=["Alpha - First"], save=False)

    assert result["track_count"] == 1
    assert "broader" in result["not_found"][0]["error"]
    with pytest.raises(GrooveError, match="broader"):
        await playlist.build(style="zzz")
