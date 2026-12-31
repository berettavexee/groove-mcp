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


PAGE = "https://www.deezer.com/artist/"
KNOWN = {
    # Deezer ID: number on MusicBrainz, name, aliases, description, fans
    10: (1, "LISA", [], "BLACKPINK", 600_000),
    11: (2, "LiSA", ["LISA"], "Japanese pop/rock singer", 145_000),
    20: (3, "Covenant", [], "Swedish futurepop band", 20_000),
    21: (4, "The Kovenant", ["Covenant"], "Norwegian metal band", 6_000),
}


def mb_id(number):
    return f"00000000-0000-0000-0000-{number:012}"


def mb_artist(deezer_id, page=None):
    number, name, aliases, description, _ = KNOWN[deezer_id]
    links = [{"type": "free streaming", "url": {"resource": page}}] if page else []
    return {
        "id": mb_id(number),
        "name": name,
        "disambiguation": description,
        "country": "XX",
        "aliases": [{"name": a} for a in aliases],
        "relations": links,
    }


def page_of(deezer_id, *others):
    """What MusicBrainz knows of a Deezer page, which some homonyms share."""
    relations = [{"artist": mb_artist(i)} for i in (deezer_id, *others)]
    return {"resource": f"{PAGE}{deezer_id}", "relations": relations}


@pytest.fixture
def homonyms(api):
    """Search on MusicBrainz always gives the wrong artist first."""
    api.add(
        f"{DEEZER}/search/artist",
        {"data": [{"id": i, "name": k[1], "nb_fan": k[4]} for i, k in KNOWN.items()]
         + [{"id": 12, "name": "Lisa", "nb_fan": 2}]},
    )  # fmt: skip
    order = [11, 10, 21, 20]
    api.add(
        f"{MB}/artist",
        {"count": 4, "offset": 0, "artists": [mb_artist(i) for i in order]},
    )
    for i in KNOWN:
        api.add(f"{DEEZER}/artist/{i}/top", {"data": []})
        api.add(f"{DEEZER}/artist/{i}/related", {"data": []})
        api.add(f"{DEEZER}/artist/{i}/albums", {"data": []})
        api.add(f"{MB}/artist/{mb_id(KNOWN[i][0])}", mb_artist(i, f"{PAGE}{i}"))
    api.add(f"{MB}/release-group", {"release-groups": []})
    api.add("https://labs.api.listenbrainz.org/similar-artists/json", [])
    api._routes[f"{MB}/url"].clear()
    return api


@pytest.mark.parametrize(
    ("name", "deezer_id", "other"),
    [
        ("LISA", 10, "LiSA"),
        ("Lisa", 10, "LiSA"),
        ("LiSA", 11, "LISA"),  # nobody writes it like this by chance
        ("Covenant", 20, "The Kovenant"),
    ],
)
async def test_homonyms_are_told_apart(homonyms, name, deezer_id, other):
    homonyms.add(f"{MB}/url", {"urls": [page_of(i) for i in KNOWN]})

    artist = await music.lookup_artist(name)

    number, exact_name, _, description, fans = KNOWN[deezer_id]
    assert artist["name"] == exact_name
    assert artist["disambiguation"] == description
    assert artist["deezer_fans"] == fans
    assert artist["ids"] == {
        "deezer_artist": deezer_id,
        "musicbrainz_artist": mb_id(number),
    }
    assert [h["name"] for h in artist["homonyms"]] == [other]
    assert artist["homonyms"][0]["disambiguation"]
    # In a single request, whatever the number of homonyms.
    assert homonyms.urls().count(f"{MB}/url") == 1


@pytest.mark.parametrize(("name", "deezer_id"), [("LISA", 10), ("LiSA", 11)])
async def test_homonyms_when_musicbrainz_is_saturated(homonyms, name, deezer_id):
    """It did not tell whose page it is, but the artists found by name have a link."""
    homonyms.add(f"{MB}/url", status=503)

    artist = await music.lookup_artist(name)

    number, exact_name, *_ = KNOWN[deezer_id]
    assert artist["name"] == exact_name
    assert artist["ids"]["musicbrainz_artist"] == mb_id(number)
    assert mb_id(number) not in [h.get("mbid") for h in artist["homonyms"]]


async def test_the_data_of_a_homonym_is_not_used(homonyms):
    """MusicBrainz does not know this page, but knows that the others are not it."""
    homonyms.add(f"{MB}/url", status=404)
    for i in KNOWN:
        url = f"{MB}/artist/{mb_id(KNOWN[i][0])}"
        homonyms._routes[url].clear()
        homonyms.add(url, mb_artist(i, f"{PAGE}999"))

    artist = await music.lookup_artist("LISA")

    assert artist["ids"] == {"deezer_artist": 10}
    assert "disambiguation" not in artist
    assert "homonyms" in artist["sources"]["musicbrainz"]
    # A description is not given to a page because of its name either.
    on_deezer, on_musicbrainz = artist["homonyms"][:2]
    assert on_deezer == {"name": "LiSA", "deezer_id": 11, "deezer_fans": 145_000}
    assert on_musicbrainz["disambiguation"] == "Japanese pop/rock singer"


@pytest.mark.parametrize(
    ("albums", "found"),
    [(["Leo-Nine", "Lisa"], True), (["Lisa", "Best Of", "Other"], False)],
)
async def test_an_album_tells_homonyms_apart(homonyms, albums, found):
    """When no page is known. Two artists may have an album with their own name."""
    homonyms.add(f"{MB}/url", status=404)
    for i in KNOWN:
        url = f"{MB}/artist/{mb_id(KNOWN[i][0])}"
        homonyms._routes[url].clear()
        homonyms.add(url, mb_artist(i))
    homonyms._routes[f"{MB}/release-group"].clear()
    groups = [{"id": mb_id(50 + i), "title": t}
              for i, t in enumerate(["LEO-NiNE", "LiSA", "Best Of"])]  # fmt: skip
    homonyms.add(f"{MB}/release-group", {"release-groups": groups})
    homonyms._routes[f"{DEEZER}/artist/11/albums"].clear()
    homonyms.add(
        f"{DEEZER}/artist/11/albums",
        {"data": [{"id": i, "title": t} for i, t in enumerate(albums)]},
    )

    artist = await music.lookup_artist("LiSA")

    assert artist["ids"].get("musicbrainz_artist") == (mb_id(2) if found else None)


@pytest.fixture
def described(homonyms):
    """Homonyms that may be chosen by their description."""
    homonyms.add(f"{MB}/url", {"urls": [page_of(i) for i in KNOWN]})
    for i, k in KNOWN.items():
        homonyms.add(f"{DEEZER}/artist/{i}", {"id": i, "name": k[1], "nb_fan": k[4]})
    return homonyms


@pytest.mark.parametrize(
    ("name", "deezer_id"),
    [
        ("Covenant (metal)", 21),  # the band is not even named like this any more
        ("Covenant [Norwegian metal group]", 21),
        ("Covenant (futurepop)", 20),
        ("Covenant (Swedish future-pop)", 20),
        ("Lisa (Japanese singer)", 11),
        ("Lisa (11)", 11),
        ("LiSA (Blackpink)", 10),
    ],
)
async def test_a_homonym_is_chosen(described, name, deezer_id):
    artist = await music.lookup_artist(name)

    number, exact_name, *_ = KNOWN[deezer_id]
    assert artist["name"] == exact_name
    assert artist["ids"] == {
        "deezer_artist": deezer_id,
        "musicbrainz_artist": mb_id(number),
    }


async def test_an_unknown_homonym_is_not_replaced(described):
    """The suggestions may be used as they are."""
    with pytest.raises(NotFoundError) as error:
        await music.lookup_artist("Covenant (polka)")

    assert error.value.suggestions == [
        "Covenant (Norwegian metal band)",
        "Covenant (Swedish futurepop band)",
    ]
    for name in error.value.suggestions:
        assert await music.lookup_artist(name)


@pytest.mark.parametrize("album", ["Animatronic", "Other"])
async def test_the_page_of_a_more_famous_homonym_is_not_used(described, album):
    """MusicBrainz links both Nirvana to the page which has the songs of only one.

    The other one may have a page that MusicBrainz does not know.
    """

    def replace(url, answer):
        described._routes[url].clear()
        described.add(url, answer)

    pages = [page_of(20, 21), {"resource": f"{PAGE}30", "relations": []}]
    replace(f"{MB}/url", {"urls": pages})
    replace(f"{MB}/artist/{mb_id(4)}", mb_artist(21, f"{PAGE}20"))
    known = [
        mb_artist(i) | {"tags": [{"name": "x", "count": 30 - i}]} for i in (20, 21)
    ]
    replace(f"{MB}/artist", {"count": 2, "offset": 0, "artists": known})
    group = {"id": mb_id(50), "title": "Animatronic"}
    replace(f"{MB}/release-group", {"release-groups": [group]})
    found = [{"id": i, "name": "Covenant", "nb_fan": 50 - i} for i in (20, 30)]
    replace(f"{DEEZER}/search/artist", {"data": found})
    described.add(f"{DEEZER}/artist/30/albums", {"data": [{"id": 1, "title": album}]})
    described.add(f"{DEEZER}/artist/30/top", {"data": []})
    described.add(f"{DEEZER}/artist/30/related", {"data": []})

    artist = await music.lookup_artist("Covenant (metal)")

    assert artist["ids"]["musicbrainz_artist"] == mb_id(4)
    assert artist["ids"].get("deezer_artist") == (
        30 if album == "Animatronic" else None
    )


async def test_a_name_may_have_brackets(described):
    """It is not a precision, and nothing else has to be asked."""
    described._routes[f"{DEEZER}/search/artist"].clear()
    names = ["Covenant", "Covenant (UK)"]
    described.add(
        f"{DEEZER}/search/artist",
        {"data": [{"id": 20 + i, "name": n, "nb_fan": 9 - i}
                  for i, n in enumerate(names)]},
    )  # fmt: skip

    page, mbid = await music.find_page("Covenant (UK)")

    assert (page["name"], mbid) == ("Covenant (UK)", None)
    assert f"{MB}/artist" not in described.urls()


async def test_a_useless_precision_is_ignored(described):
    """When there is nobody else with this name."""
    described._routes[f"{MB}/artist"].clear()
    described.add(f"{MB}/artist", {"count": 1, "offset": 0, "artists": [mb_artist(20)]})

    page, _ = await music.find_page("Covenant (the best)")

    assert page["id"] == 20


async def test_a_song_of_the_chosen_homonym(described):
    songs = [
        {"id": 100 + i, "title": "Mirror", "rank": rank, "readable": True, "duration": 200,
         "artist": {"id": i, "name": KNOWN[i][1]}, "album": {"title": "Album"}}
        for i, rank in ((20, 900_000), (21, 10))
    ]  # fmt: skip
    described.add(f"{DEEZER}/search/track", {"data": songs})

    assert (await music.search_deezer_track("Mirror", "Covenant"))["id"] == 120
    assert (await music.search_deezer_track("Mirror", "Covenant (metal)"))["id"] == 121


async def test_a_song_tells_homonyms_apart_on_genius(homonyms, monkeypatch):
    monkeypatch.setattr(settings, "genius_access_token", "tok")
    homonyms.add(f"{MB}/url", page_of(11))
    homonyms._routes[f"{DEEZER}/artist/11/top"].clear()
    homonyms.add(
        f"{DEEZER}/artist/11/top", {"data": [{"id": 1, "title": "Gurenge (TV Size)"}]}
    )
    songs = [("MONEY", 77, "LISA"), ("紅蓮華 (Gurenge)", 88, "LiSA")]
    hits = [
        {"result": {"id": i, "title": t, "primary_artist": {"id": i, "name": n}}}
        for t, i, n in songs
    ]
    homonyms.add("https://api.genius.com/search", {"response": {"hits": hits}})
    homonyms.add(
        "https://api.genius.com/artists/88",
        {"response": {"artist": {"id": 88, "name": "LiSA",
                                 "description": {"plain": "Sings Gurenge"}}}},
    )  # fmt: skip

    artist = await music.lookup_artist("LiSA")

    assert artist["genius"]["description"] == "Sings Gurenge"


LB = "https://api.listenbrainz.org/1/metadata"
SHAARGHOT = "51e3a04e-9bf5-4efc-a4ea-72de4a9f0803"


@pytest.fixture
def saturated(api, monkeypatch):
    """MusicBrainz refuses everything, and ListenBrainz can take over."""
    monkeypatch.setattr(settings, "listenbrainz_token", "tok")
    api._routes[f"{MB}/url"].clear()
    for path in ("url", "artist", f"artist/{SHAARGHOT}", "release-group"):
        api.add(f"{MB}/{path}", status=503, headers={"Retry-After": "1"})
    page = {"id": 4846440, "name": "Shaârghot", "nb_fan": 5000}
    api.add(f"{DEEZER}/search/artist", {"data": [page]})
    song = {"id": 1, "title": "Break Your Body (Live)", "album": {"title": "Vol. 2"}}
    api.add(f"{DEEZER}/artist/4846440/top", {"data": [song]})
    api.add(f"{DEEZER}/artist/4846440/related", {"data": []})
    song = {"recording_name": "Break Your Body", "artist_mbids": [SHAARGHOT]}
    api.add(f"{LB}/lookup/", song)
    api.add(f"{LB}/artist/", load("listenbrainz_artist"))
    api.add("https://labs.api.listenbrainz.org/similar-artists/json", [])
    api.add(
        "https://www.wikidata.org/w/api.php",
        {"entities": {"Q98385266": {"sitelinks": {"frwiki": {"title": "S"}}}}},
    )
    api.add(
        "https://fr.wikipedia.org/api/rest_v1/page/summary/S",
        load("wikipedia_summary"),
    )
    return api


ON_DEEZER = {
    "data": [
        {"id": i, "title": title, "record_type": kind, "release_date": date}
        for i, (title, kind, date) in enumerate(
            [
                ("Vol. 2 (Deluxe Edition)", "album", "2019-02-08"),
                ("Vol. 2", "album", "2019-02-08"),
                ("Vol. 2", "album", "2021-01-01"),
                ("Vol. 1", "album", "2016-01-06"),
                ("Vol. 1 (Live)", "album", "2017-01-01"),
                ("Live at La Cigale", "album", "2025-10-01"),
                ("Shaârghot (Best Of)", "album", "2024-01-01"),
                ("Mad Party", "ep", "2013-07-13"),
                ("Jump", "single", "2023-01-01"),
            ]
        )
    ]
}


def asked(api, host):
    return [r for r in api.requests if r.url.host == host]


async def test_listenbrainz_takes_over_from_musicbrainz(saturated):
    artist = await music.lookup_artist("Shaârghot", "fr")

    assert artist["ids"]["musicbrainz_artist"] == SHAARGHOT
    assert (artist["type"], artist["area"]) == ("Group", "Paris")
    assert artist["life_span"] == {"begin": "2011"}
    assert artist["genres"] == ["industrial metal", "metal", "electropunk"]
    assert artist["wikipedia"]["lang"] == "fr"
    assert [a["title"] for a in artist["studio_albums"]] == [
        "Vol. 1",
        "Vol.2 : The Advent Of Shadow",
        "Vol. III - Let Me Out",
    ]
    assert [(e["title"], e["date"]) for e in artist["eps"]] == [
        ("Mad Party", "2013-07-13"),
        ("Break Your Body", "2017-11-25"),
    ]
    assert artist["sources"]["musicbrainz"].startswith("error")
    assert artist["sources"]["listenbrainz_artist"] == "ok"
    # It was given up after a single request, with its retries.
    assert {r.url.path for r in asked(saturated, "musicbrainz.org")} == {"/ws/2/url"}
    lookup = next(r for r in saturated.requests if r.url.path.endswith("/lookup/"))
    assert lookup.url.params["recording_name"] == "Break Your Body"


def answer(api, song="Break Your Body", **change):
    """What ListenBrainz knows of the artist of this song."""
    api._routes[f"{LB}/artist/"].clear()
    api.add(f"{LB}/artist/", [{**load("listenbrainz_artist")[0], **change}])
    api._routes[f"{LB}/lookup/"].clear()
    api.add(f"{LB}/lookup/", {"recording_name": song, "artist_mbids": [SHAARGHOT]})


async def test_a_second_chance_when_listenbrainz_cannot_take_over(saturated):
    """It does not find those whose main name is in another alphabet."""
    saturated._routes[f"{LB}/lookup/"].clear()
    saturated.add(f"{LB}/lookup/", {})
    for path in ("artist", f"artist/{SHAARGHOT}", "release-group"):
        saturated._routes[f"{MB}/{path}"].clear()
    described = {"id": SHAARGHOT, "name": "Shaârghot", "country": "FR"}
    found = {"count": 1, "offset": 0, "artists": [described]}
    saturated.add(f"{MB}/artist", found)
    saturated.add(f"{MB}/artist/{SHAARGHOT}", described)
    group = {"id": mb_id(1), "title": "Vol. 1", "primary-type": "Album"}
    saturated.add(f"{MB}/release-group", {"release-groups": [group]})

    artist = await music.lookup_artist("Shaârghot", "fr")

    assert artist["country"] == "FR"
    assert artist["studio_albums"] == [{"title": "Vol. 1", "mbid": mb_id(1)}]
    assert artist["sources"]["musicbrainz"] == "ok"


@pytest.mark.parametrize(
    "change",
    [
        {"rels": {}},
        {"name": "シャールゴット"},  # with a link to the page
        {"song": "Other Song"},  # same
    ],
)
async def test_the_same_artist_on_listenbrainz(saturated, change):
    answer(saturated, **change)

    artist = await music.lookup_artist("Shaârghot", "fr")

    assert artist["ids"]["musicbrainz_artist"] == SHAARGHOT


@pytest.mark.parametrize(
    "change",
    [
        {"rels": {"free streaming": f"{PAGE}999"}},
        # The remix of a song has the name of the artist, but the MBID of who made it.
        {"rels": {}, "name": "Noc.V", "song": "Break Your Body (Noc.V Remix)"},
        {"rels": {}, "song": "Other Song"},
    ],
)
async def test_someone_else_on_listenbrainz_is_not_used(saturated, change):
    answer(saturated, **change)
    saturated.add(f"{DEEZER}/artist/4846440/albums", ON_DEEZER)

    artist = await music.lookup_artist("Shaârghot", "fr")

    assert artist["ids"] == {"deezer_artist": 4846440}
    assert "genres" not in artist
    assert "surely" in artist["sources"]["listenbrainz_artist"]
    assert artist["studio_albums"][0]["deezer_id"] == 3


async def test_deezer_lists_the_albums_without_a_token(saturated, monkeypatch):
    monkeypatch.setattr(settings, "listenbrainz_token", "")
    saturated.add(f"{DEEZER}/artist/4846440/albums", ON_DEEZER)

    artist = await music.lookup_artist("Shaârghot", "fr")

    # Neither the reissues, the live albums, the best of nor the singles.
    assert artist["studio_albums"] == [
        {"title": "Vol. 1", "date": "2016-01-06", "deezer_id": 3},
        {"title": "Vol. 2", "date": "2019-02-08", "deezer_id": 1},
    ]
    assert [e["title"] for e in artist["eps"]] == ["Mad Party"]
    assert asked(saturated, "api.listenbrainz.org") == []
    # Whose page it is, then a search by name, and nothing more.
    paths = {r.url.path for r in asked(saturated, "musicbrainz.org")}
    assert paths == {"/ws/2/url", "/ws/2/artist"}


async def test_only_the_albums_come_from_listenbrainz(saturated):
    """MusicBrainz described the artist, then stopped answering."""
    saturated._routes[f"{MB}/url"].clear()
    page = {"resource": f"{PAGE}4846440", "relations": [{"artist": {"id": SHAARGHOT}}]}
    saturated.add(f"{MB}/url", page)
    saturated._routes[f"{MB}/artist/{SHAARGHOT}"].clear()
    described = {"id": SHAARGHOT, "name": "Shaârghot", "country": "FR"}
    saturated.add(f"{MB}/artist/{SHAARGHOT}", described)

    artist = await music.lookup_artist("Shaârghot", "fr")

    assert artist["country"] == "FR"
    assert artist["sources"]["musicbrainz_albums"].startswith("error")
    assert len(artist["studio_albums"]) == 3
    assert f"{LB}/lookup/" not in saturated.urls()  # its MBID is known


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


def found_albums(*albums):
    """Results of a search, from (title, artist) or (title, artist, type)."""
    return {"data": [
        {"id": i, "title": title, "artist": {"id": 1, "name": artist},
         "record_type": kind[0] if kind else "album"}
        for i, (title, artist, *kind) in enumerate(albums)
    ]}  # fmt: skip


@pytest.mark.parametrize(
    ("asked", "albums", "expected"),
    [
        # The original edition, unless another one is asked for.
        ("Midnights", ["Midnights (3am Edition)", "Midnights"], "Midnights"),
        (
            "Midnights (3am Edition)",
            ["Midnights", "Midnights (3am Edition)"],
            "Midnights (3am Edition)",
        ),
        ("Stage Four", ["Stage Four (Deluxe Edition)"], "Stage Four (Deluxe Edition)"),
        ("Alfredo", ["Alfredo 2", "Alfredo"], "Alfredo"),
        # What people add to a title, or write in another way.
        ("Un Verano Sin Ti (A Summer Without You)", ["Un Verano Sin Ti"], None),
        ("All Born Screaming / Todos Nacen Gritando", ["All Born Screaming"], None),
        ("What We Drew (우리가 그려왔던)", ["WHAT WE DREW 우리가 그려왔던"], None),
        ("★ (Blackstar)", ["Blackstar"], None),
    ],
)
async def test_the_edition_of_an_album(api, asked, albums, expected):
    found = found_albums(*((title, "Someone") for title in albums))
    api.add(f"{DEEZER}/search/album", found)

    album, *_ = await music.search_deezer_album(asked, "Someone")

    assert album["title"] == (expected or albums[0])


async def test_an_album_is_preferred_to_its_single(api):
    single, album = ("Starboy", "The Weeknd", "single"), ("Starboy", "The Weeknd")
    api.add(f"{DEEZER}/search/album", found_albums(single, album))

    found = await music.search_deezer_album("Starboy", "The Weeknd")

    assert [a["id"] for a in found] == [1]


@pytest.mark.parametrize(
    ("explicit", "expected"),
    [
        ([False, True, True], [1, 2]),
        ([False, False, False], [0, 1, 2]),  # nothing to censor
    ],
)
async def test_the_same_album_several_times(api, explicit, expected):
    found = found_albums(*[("GNX", "Kendrick Lamar")] * 3, ("GNX", "Someone Else"))
    found["data"][3]["artist"]["id"] = 2
    for album, is_explicit in zip(found["data"], explicit, strict=False):
        album["explicit_lyrics"] = is_explicit
    api.add(f"{DEEZER}/search/album", found)

    albums = await music.search_deezer_album("GNX", "Kendrick Lamar")

    assert [a["id"] for a in albums] == expected


@pytest.fixture
def self_titled(api):
    """Search results are not dated, and the first album has the exact title."""
    titles = ["Alpha", "Alpha (LP2) (Deluxe)", "Alpha (LP2)", "Alpha (LP3)", "Other"]
    api.add(f"{DEEZER}/search/album", found_albums(*((t, "Alpha") for t in titles)))
    for i, year in enumerate((1999, 2016, 2016, 2019)):
        detail = {"id": i, "release_date": f"{year}-01-01"}
        api.add(f"{DEEZER}/album/{i}", detail)
    return api


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (None, "Alpha"),
        (1999, "Alpha"),
        (2016, "Alpha (LP2)"),  # not its special edition
        (2019, "Alpha (LP3)"),
        (2007, "Alpha"),  # maybe the date of another edition
    ],
)
async def test_the_year_of_an_album_named_after_its_artist(self_titled, year, expected):
    albums = await music.search_deezer_album("Alpha", "Alpha", year)

    assert [a["title"] for a in albums] == [expected]
    assert len(self_titled.requests) == (5 if year else 1)


async def test_an_undated_album_does_not_prevent_from_finding_another(self_titled):
    self_titled._routes[f"{DEEZER}/album/0"].clear()
    self_titled.add(f"{DEEZER}/album/0", status=404)

    albums = await music.search_deezer_album("Alpha", "Alpha", 2019)

    assert [a["title"] for a in albums] == ["Alpha (LP3)"]


async def test_the_year_of_other_albums_takes_no_request(self_titled):
    await music.search_deezer_album("Other", "Alpha", 2016)

    assert len(self_titled.requests) == 1


def song(number, title, rank, status):
    return {
        "id": number, "title": title, "rank": rank, "readable": True, "duration": 200,
        "artist": {"id": 1, "name": "Alpha"}, "album": {"title": "Album"},
        "explicit_content_lyrics": status,
    }  # fmt: skip


@pytest.mark.parametrize(
    ("asked", "expected"), [("Hit", 2), ("Hit (Radio Edit)", 1), ("Hit (Remix)", 3)]
)
async def test_a_censored_song_is_avoided(api, asked, expected):
    """Even when it is the most popular one, unless this version is asked for."""
    api.add(f"{DEEZER}/search/track", {"data": [
        song(1, "Hit (Radio Edit)", 900, 3), song(2, "Hit", 500, 1),
        song(3, "Hit (Remix)", 990, 1),
    ]})  # fmt: skip

    assert (await music.search_deezer_track(asked, "Alpha"))["id"] == expected


async def test_a_second_search_may_find_the_uncensored_song(api):
    censored, original = song(1, "Hit", 900, 3), song(2, "Hit", 500, 1)
    api.add(f"{DEEZER}/search/track", {"data": [censored]})
    api.add(f"{DEEZER}/search/track", {"data": [censored, original]})

    assert (await music.search_deezer_track("Hit", "Alpha"))["id"] == 2


async def test_a_censored_song_is_better_than_nothing(api):
    remix = song(2, "Hit (Remix)", 990, 1)
    api.add(f"{DEEZER}/search/track", {"data": [song(1, "Hit", 900, 3), remix]})

    assert (await music.search_deezer_track("Hit", "Alpha"))["id"] == 1


async def test_a_simpler_search_finds_an_album(api):
    api.add(f"{DEEZER}/search/album", {"data": []})
    api.add(f"{DEEZER}/search/album", found_albums(("Kumoyo Island", "Kikagaku Moyo")))

    await music.search_deezer_album("Kumoyo Island (雲)", "Kikagaku Moyo (幾何学模様)")

    assert api.params()["q"] == "Kikagaku Moyo Kumoyo Island"


async def test_the_same_title_by_someone_else_is_only_suggested(api):
    others = found_albums(("Diamond Jubilee", "Bent Denim"))
    api.add(f"{DEEZER}/search/album", others)

    with pytest.raises(NotFoundError) as error:
        await music.search_deezer_album("Diamond Jubilee", "Cindy Lee")

    assert error.value.suggestions == ["Diamond Jubilee by Bent Denim"]
    assert [r.url.params["q"] for r in api.requests] == [
        "Cindy Lee Diamond Jubilee",
        "Diamond Jubilee",
    ]
