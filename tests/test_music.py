"""Tests for the lookups merging several catalogs, on recorded responses."""

import pytest

from groove_mcp import music
from groove_mcp.config import settings
from groove_mcp.errors import NotFoundError

from .conftest import load

DEEZER = "https://api.deezer.com"
MB = "https://musicbrainz.org/ws/2"
SEARCH = "https://labs.api.listenbrainz.org/recording-search/json"
ARTIST = "056e4f3e-d505-4dad-8ec1-d04f521cbb56"
RECORDING = "60fa767a-d85d-4991-82bc-4294e0b11ae7"
DISCOVERY = "48117b90-a16e-34ca-a514-19c702df1158"

ALBUM = {
    "id": 302127,
    "title": "Discovery",
    "upc": "724384960650",
    "label": "Daft Life Ltd./ADA France",
    "record_type": "album",
    "release_date": "2001-03-07",
    "nb_tracks": 14,
    "duration": 3662,
    "cover_xl": "https://cdn/cover.jpg",
    "artist": {"id": 27, "name": "Daft Punk"},
    "genres": {"data": [{"id": 113, "name": "Dance"}]},
    "tracks": {"data": [{"id": 3135553, "title": "One More Time", "duration": 320}]},
}


def add_track(api):
    api.add(f"{DEEZER}/search/track", load("deezer_search_tracks"))
    api.add(f"{DEEZER}/track/3135553", load("deezer_track"))
    api.add(f"{DEEZER}/track/isrc:GBDUW0000053", load("deezer_track"))
    api.add(f"{DEEZER}/album/302127", ALBUM)


def add_recording(api):
    api.add(f"{MB}/isrc/GBDUW0000053", load("musicbrainz_isrc"))
    api.add(f"{MB}/recording/{RECORDING}", load("musicbrainz_recording"))


async def test_track_lookup_merges_the_sources(api):
    add_track(api)
    add_recording(api)
    api.add("https://lrclib.net/api/get", load("lrclib_get"))

    track = await music.lookup_track("one more time", "daft punk")

    assert track["title"] == "One More Time"
    assert track["album"] == "Discovery"
    assert track["label"] == "Daft Life Ltd./ADA France"
    assert track["first_release_date"] == "2000"
    assert "house" in track["genres"]
    assert {"role": "vocal", "name": "Romanthony"}.items() <= next(
        c for c in track["credits"] if c["role"] == "vocal"
    ).items()
    assert track["lyrics"] == {
        "lrclib_id": 250327,
        "instrumental": False,
        "synced_available": True,
    }
    assert track["ids"]["deezer_track"] == 3135553
    assert track["ids"]["musicbrainz_recording"] == RECORDING
    # The recording is on several albums: this is the one Deezer mentions.
    assert track["ids"]["musicbrainz_release_group"] == DISCOVERY
    assert set(track["sources"].values()) == {"ok"}


async def test_track_lookup_by_isrc_with_lyrics(api):
    add_track(api)
    add_recording(api)
    api.add("https://lrclib.net/api/get", load("lrclib_get"))

    track = await music.lookup_track(isrc="GBDUW0000053", lyrics=True)

    assert track["title"] == "One More Time"
    assert track["lyrics"]["text"] == "(lyrics)"
    assert f"{DEEZER}/search/track" not in api.urls()


async def test_a_failing_source_is_reported_not_fatal(api):
    add_track(api)
    api.add(f"{MB}/isrc/GBDUW0000053", status=503)
    api.add("https://lrclib.net/api/get", status=404)

    track = await music.lookup_track("One More Time", "Daft Punk")

    assert track["title"] == "One More Time"
    assert track["genres"] == ["Dance"]  # from Deezer instead
    assert track["sources"]["musicbrainz"].startswith("error: MusicBrainz")
    assert track["sources"]["lrclib"] == "not found"


async def test_track_unknown_to_deezer_comes_from_musicbrainz(api):
    api.add(f"{DEEZER}/search/track", {"data": []})
    api.add(f"{MB}/recording", {
        "count": 1,
        "offset": 0,
        "recordings": load("musicbrainz_isrc")["recordings"],
    })  # fmt: skip
    api.add(f"{MB}/recording/{RECORDING}", load("musicbrainz_recording"))
    api.add("https://lrclib.net/api/get", load("lrclib_get"))

    track = await music.lookup_track("One More Time", "Daft Punk")

    assert track["duration_seconds"] == 321
    assert "deezer_track" not in track["ids"]
    assert track["sources"]["deezer"].startswith("not found")


async def test_unknown_track(api):
    api.add(f"{DEEZER}/search/track", load("deezer_search_tracks"))
    api.add(f"{MB}/recording", {"count": 0, "offset": 0, "recordings": []})
    api.add("https://lrclib.net/api/get", status=404)
    api.add(SEARCH, [])
    api.add(f"{DEEZER}/search/artist", {"data": []})

    # Deezer always answers something: a poor match must not be returned.
    with pytest.raises(NotFoundError, match="Track not found"):
        await music.lookup_track("Yesterday", "The Beatles")


async def test_a_title_or_an_identifier_is_required(api):
    with pytest.raises(ValueError, match="title"):
        await music.lookup_track(artist="Daft Punk")
    with pytest.raises(ValueError, match="title"):
        await music.lookup_album(artist="Daft Punk")
    with pytest.raises(ValueError, match="Invalid UPC"):
        await music.lookup_album(upc="1 OR artist:x")
    api.assert_not_called()


async def test_album_lookup(api):
    api.add(f"{DEEZER}/album/upc:724384960650", ALBUM)
    api.add(f"{MB}/release", load("musicbrainz_search_releases"))
    api.add(f"{MB}/release-group/{DISCOVERY}", load("musicbrainz_release_group"))
    api.add(
        "https://www.wikidata.org/w/api.php",
        {"entities": {"Q1901313": {"sitelinks": {"frwiki": {"title": "Discovery"}}}}},
    )
    api.add(
        "https://fr.wikipedia.org/api/rest_v1/page/summary/Discovery",
        load("wikipedia_summary"),
    )

    album = await music.lookup_album(upc="724384960650", lang="fr")

    assert album["title"] == "Discovery"
    assert album["type"] == "Album"
    assert album["release_date"] == "2001-03-07"
    assert album["first_release_date"] == "2001-02-26"
    assert album["tracks"][0]["deezer_id"] == 3135553
    assert album["wikipedia"]["lang"] == "fr"
    assert album["ids"]["musicbrainz_release_group"] == DISCOVERY


async def test_artist_lookup(api):
    homonym = {"id": 1, "name": "Daft Punk", "nb_fan": 3}
    famous = {"id": 27, "name": "Daft Punk", "nb_fan": 5263917}
    api.add(f"{DEEZER}/search/artist", {"data": [homonym, famous]})
    api.add(f"{DEEZER}/artist/27/top", {"data": [load("deezer_track")]})
    api.add(f"{MB}/artist", load("musicbrainz_search_artists"))
    api.add(f"{MB}/artist/{ARTIST}", load("musicbrainz_artist"))
    api.add(f"{MB}/release-group", load("musicbrainz_release_groups"))
    api.add("https://www.wikidata.org/w/api.php", load("wikidata_entity"))
    api.add(
        "https://fr.wikipedia.org/api/rest_v1/page/summary/Daft_Punk",
        load("wikipedia_summary"),
    )
    api.add(
        "https://labs.api.listenbrainz.org/similar-artists/json",
        load("listenbrainz_similar_artists"),
    )

    artist = await music.lookup_artist("daft punk", "fr")

    assert artist["name"] == "Daft Punk"
    assert artist["ids"] == {"deezer_artist": 27, "musicbrainz_artist": ARTIST}
    assert artist["wikipedia"]["extract"].startswith("Daft Punk est")
    assert artist["studio_albums"][0]["title"] == "Homework"
    assert artist["top_tracks"][0]["title"] == "One More Time"
    assert artist["similar_artists"][0]["name"] == "Nile Rodgers"
    assert set(artist["sources"].values()) == {"ok"}


async def test_little_known_artist_uses_the_other_sources(api, monkeypatch):
    monkeypatch.setattr(settings, "genius_access_token", "tok")
    api.add(f"{DEEZER}/search/artist", {"data": [{"id": 5, "name": "Daft Punk"}]})
    api.add(f"{DEEZER}/artist/5/top", {"data": []})
    api.add(f"{DEEZER}/artist/5/related", {"data": [{"id": 6, "name": "Justice"}]})
    unlinked = {**load("musicbrainz_artist"), "relations": []}
    api.add(f"{MB}/artist", load("musicbrainz_search_artists"))
    api.add(f"{MB}/artist/{ARTIST}", unlinked)
    api.add(f"{MB}/release-group", load("musicbrainz_release_groups"))
    api.add("https://labs.api.listenbrainz.org/similar-artists/json", [])
    api.add("https://api.genius.com/search", load("genius_search"))
    api.add("https://api.genius.com/artists/13585", load("genius_artist"))

    artist = await music.lookup_artist("Daft Punk")

    assert artist["similar_artists"] == [{"name": "Justice", "deezer_id": 6}]
    assert artist["genius"]["description"]
    assert artist["sources"]["listenbrainz"] == "not found"
    assert artist["sources"]["deezer_related"] == artist["sources"]["genius"] == "ok"


async def test_close_names_are_suggested(api):
    names = ["aisagasu eye shadow", "BABYMETAL"]
    artists = [{"id": i, "name": n} for i, n in enumerate(names)]
    songs = [{"id": i, "title": "x", "artist": a} for i, a in enumerate(artists)]
    api.add(f"{DEEZER}/search/artist", {"data": artists})
    api.add(f"{DEEZER}/search/track", {"data": songs})
    api.add(f"{MB}/artist", {"count": 0, "offset": 0, "artists": []})
    api.add(f"{MB}/recording", {"count": 0, "offset": 0, "recordings": []})
    api.add("https://lrclib.net/api/get", status=404)

    with pytest.raises(NotFoundError, match=r"Did you mean: aisagasu eye shadow\?$"):
        await music.lookup_artist("Aisagasu")
    with pytest.raises(NotFoundError, match=r"mean: x by aisagasu eye shadow\?$"):
        await music.lookup_track("Eye Shadow", "Aisagasu")
