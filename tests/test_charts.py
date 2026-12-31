"""Tests for the merged charts, and the playlists made from them."""

from datetime import datetime

import pytest

from groove_mcp import charts, playlist
from groove_mcp.errors import GrooveError, UpstreamUnavailableError

from .conftest import FIXTURES, load

DEEZER = "https://api.deezer.com"
KWORB = "https://kworb.net"
APPLE = (
    "https://rss.marketingtools.apple.com/api/v2/fr/music/most-played/100/songs.json"
)
SHAZAM = "https://www.shazam.com/services/charts/csv/top-200/world/"
SPOTIFY_FR = f"{KWORB}/spotify/country/fr_daily.html"


def spotify(*songs):
    rows = "".join(f"<tr><td>{i}</td><td>{s}</td></tr>" for i, s in enumerate(songs, 1))
    head = "<tr><th>Pos</th><th>Artist and Title</th></tr>"
    return f"<table>{head}{rows}</table>".encode()


def apple(*songs):
    names = [s.split(" - ") for s in songs]
    results = [
        {"id": str(i), "artistName": a, "name": t} for i, (a, t) in enumerate(names, 1)
    ]
    return {"feed": {"title": "Top", "country": "fr", "results": results}}


def titles(chart):
    return [hit.title for hit in chart.hits]


async def test_charts_are_merged(api):
    """Services neither name the same artists, nor write titles in the same way."""
    api.add(SPOTIFY_FR, content=spotify("Low - Only Here", "Tiakola - Jet Lag"))
    api.add(APPLE, apple("Ninho - Jefe", "TIAKOLA & Jorja Smith - Jet lag (feat. X)"))

    chart = await charts.get_chart("FR")

    assert titles(chart) == ["Jet Lag", "Only Here", "Jefe"]  # the first is in both
    assert chart.hits[0].names == ("Tiakola",)
    assert (chart.sources, chart.failed) == (["Spotify", "Apple Music"], [])


async def test_the_top_of_a_single_chart_is_not_lost(api):
    others = [f"Artist {i} - Song {i}" for i in range(30)]
    api.add(SPOTIFY_FR, content=spotify("First - Hit", *others))
    api.add(APPLE, apple(*others))

    chart = await charts.get_chart("fr")

    assert titles(chart).index("Hit") < 12


async def test_recorded_charts(api):
    page = (FIXTURES / "kworb_spotify_fr_daily.html").read_bytes()
    api.add(SPOTIFY_FR, content=page)
    api.add(APPLE, load("apple_chart_songs"))

    chart = await charts.get_chart("fr")

    assert chart.failed == []
    assert len(chart.hits) > 3
    assert all(hit.title and hit.names[0] for hit in chart.hits)


async def test_the_world_has_three_charts(api):
    api.add(f"{KWORB}/spotify/country/global_daily.html", content=spotify("A - One"))
    api.add(f"{KWORB}/apple_songs/index.html", content=spotify("B - Two"))
    api.add(SHAZAM, content=b"Rank,Artist,Title\n1,B,Two\n2,C,Three\n")

    chart = await charts.get_chart("global")

    assert titles(chart) == ["Two", "One", "Three"]
    assert chart.sources == ["Spotify", "Apple Music", "Shazam"]


async def test_a_chart_that_is_down_is_not_fatal(api):
    api.add(SPOTIFY_FR, status=503)
    api.add(APPLE, apple("Ninho - Jefe"))

    chart = await charts.get_chart("fr")

    assert titles(chart) == ["Jefe"]
    assert chart.failed == ["Spotify"]


async def test_a_country_without_charts(api):
    api.add(SPOTIFY_FR, status=404)
    api.add(APPLE, status=404)

    with pytest.raises(GrooveError, match="No chart for 'fr'"):
        await charts.get_chart("fr")


@pytest.mark.parametrize("place", ["france", "../x", "f", ""])
async def test_the_country_is_a_code(api, place):
    with pytest.raises(ValueError, match="country code"):
        await charts.get_chart(place)
    api.assert_not_called()


async def test_the_united_kingdom_has_two_codes():
    assert charts.check_place("UK") == charts.check_place("gb") == "gb"


# --- Playlists ---


def on_deezer(number, artist, title, **extra):
    return {
        "id": number,
        "title": title,
        "duration": 180,
        "readable": True,
        "isrc": f"FRZ0320{number:05}",
        "artist": {"id": number, "name": artist},
        "album": {"id": number, "title": "Album"},
        **extra,
    }


@pytest.fixture
def hits(api):
    songs = [
        "Tiakola - Jet Lag",
        "Mariah Carey - All I Want for Christmas Is You",
        "Djadja & Dinaz - Affaires",
        "Nobody - Unknown Song",
        "Ninho - Jefe",
    ]
    api.add(SPOTIFY_FR, content=spotify(*songs))
    api.add(APPLE, status=404)
    found = [
        on_deezer(1, "Tiakola", "Jet Lag"),
        on_deezer(2, "Mariah Carey", "All I Want for Christmas Is You"),
        on_deezer(3, "Djadja & Dinaz", "Affaires"),
        on_deezer(4, "Ninho", "Jefe"),
    ]
    api.add(f"{DEEZER}/search/track", {"data": found})
    return api


async def test_a_playlist_from_the_charts(hits):
    result = await playlist.build(chart="fr", duration_minutes=10)

    assert [t.split(" (")[0] for t in result["tracks"]] == [
        "Tiakola - Jet Lag",
        "Djadja & Dinaz - Affaires",
        "Ninho - Jefe",
    ]
    assert result["name"].startswith("Playlist top FR 20")
    assert result["notes"][:4] == [
        "Charts of the day (FR): Spotify",
        "Charts that did not answer: Apple Music",
        "Christmas songs left out of the charts: 1",
        "Songs of the charts not found on Deezer: 4. Nobody - Unknown Song",
    ]
    assert "not_found" not in result


LOOKUP = "https://itunes.apple.com/lookup"
SEARCH = "https://itunes.apple.com/search"


def sold(number, artist, title):
    return {"trackId": number, "artistName": artist, "trackName": title}


async def test_japanese_songs_have_their_latin_title(api):
    """Deezer has "Lilac", where the charts have "ライラック"."""
    api.add(SPOTIFY_FR, content=spotify("Green - ライラック", "Vaundy - しわあわせ"))
    api.add(APPLE, apple("Green - ライラック", "Green - Brand New"))
    api.add(LOOKUP, {"results": [sold(1, "GREEN", "Lilac")]})
    api.add(
        LOOKUP, {"results": [sold(7, "Other", "No"), sold(8, "Vaundy", "Shi (Live)")]}
    )
    found = [
        sold(6, "V", "別の曲"),
        sold(7, "V", "しわあわせ"),
        sold(8, "V", "しわあわせ (Live)"),
    ]
    api.add(SEARCH, {"results": found})

    chart = await charts.get_chart("fr")

    assert [(h.title, h.latin) for h in chart.hits] == [
        ("ライラック", ("GREEN", "Lilac")),
        ("しわあわせ", ("Vaundy", "Shi")),  # by search, as only Spotify has it
        ("Brand New", None),
    ]
    lookups = [dict(r.url.params) for r in api.requests if "/lookup" in str(r.url)]
    assert [p["id"] for p in lookups] == ["1", "7,8"]
    asked = len(api.requests)
    assert await charts.get_chart("fr") == chart
    assert len(api.requests) == asked


@pytest.mark.parametrize(
    "on_spotify",
    [
        "ILLIT - You're Under Arrest",
        "ILLIT - 체포하겠어",
        "아일릿 - 체포하겠어",
        "아일릿 - You're Under Arrest",
    ],
)
async def test_latin_names_merge_the_charts(api, on_spotify):
    api.add(SPOTIFY_FR, content=spotify("Alpha - Hit", on_spotify))
    api.add(APPLE, apple("아일릿 - 체포하겠어", "米津玄師 - IRIS OUT"))
    latin = [
        sold(1, "ILLIT", "You're Under Arrest"),
        sold(2, "Kenshi Yonezu", "IRIS OUT"),
    ]
    api.add(LOOKUP, {"results": latin})

    chart = await charts.get_chart("fr")

    assert [h.latin for h in chart.hits] == [
        ("ILLIT", "You're Under Arrest"),  # in both charts, thus the first
        None,
        ("Kenshi Yonezu", "IRIS OUT"),  # only the artist has another name
    ]


async def test_songs_are_not_searched_when_apple_has_no_latin_title(api):
    """Deezer has the Thai titles, which Apple does not translate."""
    api.add(SPOTIFY_FR, content=spotify("PUN - ที่เดิม"))
    api.add(APPLE, apple("Z9 - ไม่รักดีกว่า"))
    api.add(LOOKUP, {"results": [sold(1, "Z9", "ไม่รักดีกว่า")]})

    chart = await charts.get_chart("fr")

    assert [h.latin for h in chart.hits] == [None, None]
    assert SEARCH not in api.urls()


async def test_a_chart_does_without_latin_titles(api):
    api.add(SPOTIFY_FR, content=spotify("A - One"))
    api.add(APPLE, apple("Green - ライラック"))
    api.add(LOOKUP, status=403)

    chart = await charts.get_chart("fr")

    assert titles(chart) == ["One", "ライラック"]
    assert chart.failed == []


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        ("Hana Taba", ["Green - Hana Taba"]),
        ("Hanabi", []),  # another song, though its title is close
    ],
)
async def test_a_latin_title_is_the_same_on_deezer(api, found, expected):
    api.add(SPOTIFY_FR, content=spotify("Green - 花束", "Alpha - Hit"))
    api.add(APPLE, apple("Green - 花束"))
    api.add(LOOKUP, {"results": [sold(1, "Green", "Hanataba")]})
    songs = [on_deezer(1, "Green", found), on_deezer(2, "Alpha", "Hit")]
    api.add(f"{DEEZER}/search/track", {"data": songs, "total": 2})

    result = await playlist.build(chart="fr", save=False)

    assert names(result) == [*expected, "Alpha - Hit"]


async def test_an_artist_is_excluded_by_its_latin_name(api):
    api.add(SPOTIFY_FR, content=spotify("아일릿 - 체포하겠어", "Alpha - Hit"))
    api.add(APPLE, apple("아일릿 - 체포하겠어"))
    api.add(LOOKUP, {"results": [sold(1, "ILLIT", "You're Under Arrest")]})
    songs = [on_deezer(1, "ILLIT", "You're Under Arrest"), on_deezer(2, "Alpha", "Hit")]
    api.add(f"{DEEZER}/search/track", {"data": songs, "total": 2})

    result = await playlist.build(chart="fr", exclude=["Illit"], save=False)

    assert names(result) == ["Alpha - Hit"]


def names(result):
    return [t.split(" (")[0] for t in result["tracks"]]


async def test_an_exact_number_of_songs(hits):
    """The fifth song replaces the Christmas one and the one that Deezer does not have."""
    result = await playlist.build(chart="fr", chart_tracks=3)

    assert names(result) == [
        "Tiakola - Jet Lag",
        "Djadja & Dinaz - Affaires",
        "Ninho - Jefe",
    ]
    assert result["name"].startswith("Playlist top 3 FR 20")
    assert "Not enough tracks: add artists" not in result["notes"]


async def test_a_song_that_is_not_sold_here_is_replaced(api):
    api.add(SPOTIFY_FR, content=spotify("A2O - Neon", "Alpha - Hit", "Beta - Tube"))
    api.add(APPLE, apple("A2O - Neon"))
    songs = [
        on_deezer(1, "A2O", "Neon", readable=False),
        on_deezer(2, "Alpha", "Hit"),
        on_deezer(3, "Beta", "Tube"),
    ]
    api.add(f"{DEEZER}/search/track", {"data": songs, "total": 3})

    result = await playlist.build(chart="fr", chart_tracks=2, save=False)

    assert names(result) == ["Alpha - Hit", "Beta - Tube"]
    assert result["notes"][1:] == [
        "Songs of the charts not found on Deezer: 1. A2O - Neon (not available here)"
    ]


async def test_no_more_songs_than_asked(hits):
    result = await playlist.build(chart="fr", chart_tracks=1)

    assert names(result) == ["Tiakola - Jet Lag"]
    assert len([u for u in hits.urls() if "/search/track" in u]) == 1


async def test_a_chart_that_is_too_short_is_reported(hits):
    result = await playlist.build(chart="fr", chart_tracks=20)

    assert result["track_count"] == 3
    assert "Only 3 songs of the charts are suitable" in result["notes"]


async def test_the_number_does_not_count_the_songs_asked_for(hits):
    result = await playlist.build(
        chart="fr", chart_tracks=2, tracks=["Tiakola - Jet Lag"]
    )

    assert names(result) == [
        "Tiakola - Jet Lag",
        "Djadja & Dinaz - Affaires",
        "Ninho - Jefe",
    ]


async def test_artists_complete_an_exact_number_of_songs(hits):
    star = {"id": 9, "name": "Star", "nb_fan": 10}
    hits.add(f"{DEEZER}/search/artist", {"data": [star]})
    own = [on_deezer(90 + i, "Star", f"Song {i}") for i in range(9)]
    own = [t | {"artist": {"id": 9, "name": "Star"}} for t in own]
    hits.add(f"{DEEZER}/artist/9/top", {"data": own})

    result = await playlist.build(
        chart="fr", chart_tracks=2, artists=["Star"], duration_minutes=15
    )

    assert [n.split(" - ")[0] for n in names(result)] == [
        "Tiakola",
        "Djadja & Dinaz",
        "Star",
        "Star",
        "Star",
    ]


async def test_an_exact_number_of_songs_of_a_period(hits):
    """Those out of the period are replaced, unlike the songs asked for by name."""
    for number, year in ((1, 2010), (3, 2026), (4, 2026)):
        details = {"id": number, "isrc": f"FRZ03{year % 100}{number:05}"}
        hits.add(
            f"{DEEZER}/track/{number}", details | {"release_date": f"{year}-01-01"}
        )
    hits.add(
        "https://musicbrainz.org/ws/2/recording",
        {"count": 0, "offset": 0, "recordings": []},
    )
    hits.add("https://itunes.apple.com/search", {"results": []})

    result = await playlist.build(chart="fr", chart_tracks=2, since=2026)

    assert names(result) == ["Djadja & Dinaz - Affaires", "Ninho - Jefe"]
    assert "outside_period" not in result


async def test_songs_that_there_is_no_time_to_date_are_not_used(hits, monkeypatch):
    monkeypatch.setattr(playlist, "BUILD_SECONDS", 0)
    monkeypatch.setattr(playlist, "MIN_DATING_SECONDS", 0)
    monkeypatch.setattr(playlist, "CHART_ROUND", 2)

    result = await playlist.build(
        chart="fr", chart_tracks=2, since=2026, tracks=["Tiakola - Jet Lag"]
    )

    assert names(result) == ["Tiakola - Jet Lag"]
    assert (
        "There was no time to date more songs of the charts: ask again"
        in result["notes"]
    )


@pytest.mark.parametrize("place", ["fr", "world"])
async def test_charts_are_asked_for_once_a_day(api, monkeypatch, place):
    api.add(SPOTIFY_FR, content=spotify("A - One"))
    api.add(APPLE, apple("B - Two"))
    api.add(f"{KWORB}/spotify/country/global_daily.html", content=spotify("A - One"))
    api.add(f"{KWORB}/apple_songs/index.html", content=spotify("B - Two"))
    api.add(SHAZAM, content=b"Rank,Artist,Title\n1,C,Three\n")
    now = datetime(2026, 12, 31, 0, 5).timestamp()
    monkeypatch.setattr("groove_mcp.cache.time.time", lambda: now)
    first = await charts.get_chart(place)
    asked = len(api.urls())

    now = datetime(2026, 12, 31, 23, 55).timestamp()
    assert await charts.get_chart(place) == first
    assert len(api.urls()) == asked == len(first.sources)

    now = datetime(2027, 1, 1, 0, 5).timestamp()
    await charts.get_chart(place)
    assert len(api.urls()) == 2 * asked


async def test_a_number_without_a_chart(api):
    with pytest.raises(ValueError, match="needs a `chart`"):
        await playlist.build(artists=["Star"], chart_tracks=20)
    api.assert_not_called()


async def test_a_refusal_of_deezer_is_not_a_missing_song(hits, monkeypatch):
    find = playlist._find_track

    async def refuse(text):
        if "Tiakola" in text:
            raise UpstreamUnavailableError("Quota exceeded")
        return await find(text)

    monkeypatch.setattr(playlist, "_find_track", refuse)

    result = await playlist.build(chart="fr", duration_minutes=10)

    assert any("did not answer for 1 songs" in note for note in result["notes"])
    assert not any("Tiakola" in note for note in result["notes"])


async def test_excluded_artists_are_not_in_the_charts(hits):
    result = await playlist.build(chart="fr", exclude=["tiakola"], duration_minutes=10)

    assert not any("Tiakola" in track for track in result["tracks"])


async def test_charts_share_the_time_with_artists(hits):
    star = {"id": 9, "name": "Star", "nb_fan": 10}
    hits.add(f"{DEEZER}/search/artist", {"data": [star]})
    own = [on_deezer(90 + i, "Star", f"Song {i}") for i in range(9)]
    own = [t | {"artist": {"id": 9, "name": "Star"}} for t in own]
    hits.add(f"{DEEZER}/artist/9/top", {"data": own})

    result = await playlist.build(chart="fr", artists=["Star"], duration_minutes=15)

    names = [t.split(" - ")[0] for t in result["tracks"]]
    assert len(names) == 5
    assert names.count("Star") in (2, 3)
    # The others keep the order of the charts.
    hits_only = [n for n in names if n != "Star"]
    assert hits_only == ["Tiakola", "Djadja & Dinaz", "Ninho"][: len(hits_only)]


async def test_a_song_of_the_charts_is_not_picked_twice(hits):
    """It is also one of the popular tracks of the artist asked for."""
    hits.add(f"{DEEZER}/search/artist", {"data": [{"id": 1, "name": "Tiakola"}]})
    top = {"data": [on_deezer(1, "Tiakola", "Jet Lag")]}
    hits.add(f"{DEEZER}/artist/1/top", top)

    result = await playlist.build(chart="fr", artists=["Tiakola"], duration_minutes=30)

    assert sum("Jet Lag" in track for track in result["tracks"]) == 1


async def test_charts_that_are_all_down(hits):
    hits._routes[SPOTIFY_FR].clear()
    hits.add(SPOTIFY_FR, status=503)

    with pytest.raises(GrooveError, match="No chart for 'fr'"):
        await playlist.build(chart="fr")
