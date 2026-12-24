"""Tests for iTunes Search API tools, on recorded responses."""

from groove_mcp import itunes
from groove_mcp.itunes import (
    get_album_tracks,
    get_artist_albums,
    get_release_years,
    search_albums,
    search_artists,
    search_tracks,
)

from .conftest import load

API = "https://itunes.apple.com"


def results(*items):
    return {"resultCount": len(items), "results": list(items)}


ALBUM, TRACK = load("itunes_album")["results"][:2]
ARTIST = {
    "wrapperType": "artist",
    "artistType": "Artist",
    "artistName": "Daft Punk",
    "artistLinkUrl": "https://music.apple.com/us/artist/daft-punk/5468295?uo=4",
    "artistId": 5468295,
    "primaryGenreName": "Dance",
    "primaryGenreId": 17,
}


async def test_search_tracks(api):
    api.add(f"{API}/search", results(TRACK))

    tracks = await search_tracks("Daft Punk", 1000, "FR")

    assert tracks[0].track_name == "One More Time"
    assert tracks[0].collection_name == "Discovery"
    assert tracks[0].artwork_url_100.startswith("https://")
    assert api.params() == {
        "term": "Daft Punk",
        "entity": "song",
        "limit": "200",
        "country": "FR",
    }


async def test_search_albums(api):
    api.add(f"{API}/search", results(ALBUM))

    albums = await search_albums("Discovery Daft Punk", 5)

    assert albums[0].collection_name == "Discovery"
    assert albums[0].track_count == 14


async def test_search_artists(api):
    api.add(f"{API}/search", results(ARTIST))

    artists = await search_artists("Daft Punk", 5)

    assert artists[0].artist_name == "Daft Punk"


async def test_get_album_tracks_skips_the_album_itself(api):
    api.add(f"{API}/lookup", load("itunes_album"))

    tracks = await get_album_tracks(697194953)

    assert [t.track_name for t in tracks] == ["One More Time", "Aerodynamic"]


async def test_get_artist_albums_sends_the_limit(api):
    # The API stops at 50 albums otherwise.
    api.add(f"{API}/lookup", results(ARTIST, ALBUM))

    albums = await get_artist_albums(5468295, 150)

    assert [a.collection_name for a in albums] == ["Discovery"]
    assert api.params()["limit"] == "150"


def song(artist, title, date):
    return {"artistName": artist, "trackName": title, "releaseDate": date}


async def test_release_years(api):
    api.add(f"{API}/search", results(
        song("Power Trip", "Hit (Remastered)", "2017-02-24T08:00:00Z"),
        song("Power Trip", "Hit", "2013-06-11T07:00:00Z"),
        song("Tribute Band", "Hit", "1999-01-01T00:00:00Z"),
        song("Power Trip", "Other Song", "1998-01-01T00:00:00Z"),
        {"artistName": "Power Trip", "trackName": "Hit"},
    ))  # fmt: skip
    api.add(f"{API}/search", results())

    known = ("Power Trip", "Hit (Swing of the Axe)")
    first = await get_release_years([known])
    both = await get_release_years([known, ("Nobody", "Nothing")])

    assert first == {known: 2013}
    assert both == {known: 2013, ("Nobody", "Nothing"): None}
    assert [r.url.params["term"] for r in api.requests] == [
        "Power Trip Hit",
        "Nobody Nothing",
    ]


async def test_release_years_respect_the_quota(api):
    api.add(f"{API}/search", results())
    songs = [("Artist", f"Song {n}") for n in range(30)]

    first = await get_release_years(songs)
    second = await get_release_years(songs)  # in the same minute
    itunes._year_requests.clear()
    third = await get_release_years(songs)

    assert list(first) == songs[:20]
    assert second == first
    assert len(third) == len(api.requests) == 30


async def test_release_years_when_refused(api):
    api.add(f"{API}/search", status=403)

    assert await get_release_years([("Artist", "Song")]) == {}
