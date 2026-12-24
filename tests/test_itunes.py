"""Tests for iTunes Search API tools, on recorded responses."""

from groove_mcp.itunes import (
    get_album_tracks,
    get_artist_albums,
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
