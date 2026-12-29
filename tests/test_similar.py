"""Tests for the similar artists, found with open data or on Deezer."""

import asyncio
import json

import pytest

from groove_mcp import listenbrainz, musicbrainz, similar
from groove_mcp.cache import get_cache
from groove_mcp.errors import UpstreamUnavailableError
from groove_mcp.similar import find_similar_artists

DEEZER = "https://api.deezer.com"
MB = "https://musicbrainz.org/ws/2/artist"
LABS = "https://labs.api.listenbrainz.org/similar-artists/json"
LISTENERS = "https://api.listenbrainz.org/1/popularity/artist"

METAL = ["thrash metal", "speed metal", "heavy metal", "groove metal", "metal"]


def mbid(number):
    return f"00000000-0000-0000-0000-{number:012}"


def profile(number, name, tags=(), country=None, aliases=()):
    """An artist of MusicBrainz, whose tags have one vote unless they are in a dict."""
    votes = tags if isinstance(tags, dict) else dict.fromkeys(tags, 1)
    return {
        "id": mbid(number),
        "name": name,
        "country": country,
        "tags": [{"name": t, "count": n} for t, n in votes.items()],
        "aliases": [{"name": a, "locale": locale} for a, locale in aliases],
    }


def close(number, name, score=50):
    return {"artist_mbid": mbid(number), "name": name, "score": score}


def fill(artists):
    """ListenBrainz knows at least 30 similar artists of those that it knows well."""
    return artists + [close(900 + i, f"Filler {i}", 1) for i in range(30)]


def on_deezer(*names):
    return {"data": [{"id": 100 + i, "name": n} for i, n in enumerate(names)]}


@pytest.fixture
def known(api):
    """Register an artist, its similar ones, their listeners and their tags."""

    def register(artists, listeners=None, tags=METAL, others=()):
        api.add(MB, {"artists": [profile(1, "Alpha", tags)]})
        api.add(MB, {"artists": list(others)})
        api.add(LABS, fill(artists))
        counts = {mbid(900 + i): 9_000_000 for i in range(30)}
        counts |= {a["artist_mbid"]: 5000 for a in artists}
        counts |= {mbid(k): n for k, n in (listeners or {}).items()}
        api.add(
            LISTENERS,
            [{"artist_mbid": k, "total_user_count": n} for k, n in counts.items()],
        )
        api.add(f"{DEEZER}/search/artist", on_deezer(*(a["name"] for a in artists)))
        return api

    return register


async def names(seeds=None, excluded=(), count=10):
    found = await find_similar_artists(seeds or {1: "Alpha"}, set(excluded), count)
    return [a["name"] for a in found]


async def test_homonyms_do_not_share_their_similar_artists(known):
    """The name leads to another Alpha: only the page on Deezer is reliable."""
    api = known([close(2, "Bravo")])
    pages = "https://musicbrainz.org/ws/2/url"
    api._routes[pages].clear()
    relations = [{"artist": {"id": mbid(n)}} for n in (7, 8)]  # who share the page
    page = {"resource": "https://www.deezer.com/artist/1", "relations": relations}
    api.add(pages, {"urls": [page]})
    api._routes[MB].clear()
    api.add(MB, {"artists": [
        profile(7, "Alpha", {"jazz": 1}), profile(8, "Alpha", {"thrash metal": 9}),
    ]})  # fmt: skip

    assert await names() == ["Bravo"]

    asked = [r.url.params["artist_mbids"] for r in api.requests if LABS in str(r.url)]
    assert asked == [mbid(8)]
    queries = [r.url.params["query"] for r in api.requests if MB in str(r.url)]
    assert queries[0].startswith("arid:")


async def test_names_are_used_when_pages_are_not_known(known):
    api = known([close(2, "Bravo")])
    pages = "https://musicbrainz.org/ws/2/url"
    api._routes[pages].clear()
    api.add(pages, status=503)

    assert await names() == ["Bravo"]


async def test_popularity_does_not_make_artists_similar(known):
    api = known(
        [close(2, "Everybody Knows", 200), close(3, "Same Fans", 100)],
        {2: 1_000_000, 3: 5000},
    )

    assert await names() == ["Same Fans", "Everybody Knows"]
    body = json.loads(next(r for r in api.requests if r.method == "POST").content)
    assert len(body["artist_mbids"]) == 32
    assert not [u for u in api.urls() if u.endswith("/related")]


async def test_a_second_request_only_needs_the_cache(known):
    api = known([close(2, "Bravo")])
    await names()
    before = len(api.requests)

    assert await names() == ["Bravo"]
    assert len(api.requests) == before


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        (METAL, ["Bravo", "No Tags"]),
        # With few genres, or only words that are not genres, nobody is an intruder.
        (METAL[:4], ["Bravo", "Jazzman", "No Tags"]),
        ([*METAL[:3], "american", "fixme label mess"], ["Bravo", "Jazzman", "No Tags"]),
    ],
)
async def test_intruders_have_no_genre_in_common(known, tags, expected):
    known(
        [close(2, "Bravo", 90), close(3, "Jazzman", 80), close(4, "No Tags", 70)],
        tags=tags,
        others=[
            profile(2, "Bravo", ["thrash metal", "punk"]),
            profile(3, "Jazzman", ["jazz", "american"]),
            profile(4, "No Tags"),
        ],
    )

    assert await names() == expected


HOUSE = {"electronic": 40, "house": 20, "french house": 20, "pop": 1, "disco": 4}


async def test_votes_tell_which_genres_matter(known):
    """Everybody has a few votes for "pop" or "house", but not many."""
    known(
        [close(2, "Rapper", 90), close(3, "Singer", 85), close(4, "House Band", 80)],
        tags=HOUSE,
        others=[
            profile(2, "Rapper", {"hip hop": 18, "house": 1, "disco": 1}),
            profile(3, "Singer", {"pop": 21, "electronic": 1}),
            profile(4, "House Band", {"french house": 9, "electronic": 8}),
        ],
    )

    assert await names() == ["House Band", "Singer", "Rapper"]


async def test_genres_saved_without_their_votes(known):
    """By an older version. They are better than nothing, and replaced when possible."""
    api = known(
        [close(2, "Jazzman", 90), close(3, "Bravo", 80)],
        others=[profile(2, "Jazzman", ["metal"]), profile(3, "Bravo", ["metal"])],
    )
    answers = api._routes.pop(MB)
    api.add(MB, status=503)
    for number, name, tags in ((2, "Jazzman", ["jazz"]), (3, "Bravo", METAL)):
        old = {"mbid": mbid(number), "name": name, "aliases": [], "tags": tags}
        get_cache().set("musicbrainz", f"/artist-profile/{mbid(number)}", old, ttl=60)
    alpha = {"mbid": mbid(1), "name": "Alpha", "aliases": [], "tags": METAL}
    get_cache().set("musicbrainz", "/artist-named/Alpha", alpha, ttl=60)

    assert await names() == ["Bravo"]
    api._routes[MB] = answers
    assert await names() == ["Jazzman", "Bravo"]


async def test_a_single_vote_proves_little(known):
    """Both only have "pop", but this is certain for one of them only."""
    house = {"electronic": 8, "house": 9}
    known(
        [close(2, "Many Votes", 90), close(3, "One Vote", 88)]
        + [close(4, "Bravo", 80), close(5, "Charlie", 78)],
        tags=HOUSE,
        others=[
            profile(2, "Many Votes", {"pop": 20}),
            profile(3, "One Vote", {"pop": 1}),
            profile(4, "Bravo", house),
            profile(5, "Charlie", house),
        ],
    )

    assert await names() == ["Bravo", "Charlie", "One Vote", "Many Votes"]


async def test_guests_of_an_album_are_not_similar(known):
    """Hardly played otherwise, and unknown to the users of MusicBrainz."""
    known(
        [close(2, "Guest", 300), close(3, "Member", 300), close(4, "Bravo", 300)],
        {2: 1000, 3: 1000, 4: 9000},
        others=[
            profile(2, "Guest"),
            profile(3, "Member", ["heavy metal"]),
            profile(4, "Bravo"),
        ],
    )

    assert await names() == ["Member", "Bravo"]


async def test_a_poorly_described_scene_has_no_guests(known):
    known(
        [close(2, "Small Band", 300)],
        {2: 1000},
        tags=METAL[:4],
        others=[profile(2, "Small Band")],
    )

    assert await names() == ["Small Band"]


async def test_other_alphabets(known):
    api = known(
        [close(2, "فيروز")],
        others=[
            profile(
                2, "فيروز", aliases=[("Fayrouz", None), ("Fairuz", "en"), ("Ф", "ru")]
            )
        ],
    )
    api._routes[f"{DEEZER}/search/artist"].clear()
    api.add(f"{DEEZER}/search/artist", on_deezer("Fairuz"))

    assert await names() == ["Fairuz"]
    searched = [r.url.params.get("q") for r in api.requests]
    assert "Fairuz" in searched
    assert "Fayrouz" not in searched  # the English name comes first


async def test_deezer_answers_for_little_known_artists(api):
    api.add(MB, {"artists": [profile(1, "Alpha", METAL)]})
    api.add(LABS, [close(2, "Famous Band")])
    api.add(f"{DEEZER}/artist/1/related", on_deezer("Bravo", "Charlie", "Delta"))

    assert await names(excluded={"charlie"}) == ["Bravo", "Delta"]
    assert len(api.requests) == 4  # two of them to know the artist


async def test_known_and_unknown_artists_are_mixed(known):
    api = known([close(2, "Bravo", 90), close(3, "Charlie", 80)])
    related = [{"id": 200 + i, "name": f"Related {i}"} for i in range(40)]
    api.add(f"{DEEZER}/artist/5/related", {"data": related})

    found = await names({1: "Alpha", 5: "Unknown"}, count=4)

    assert found == ["Related 0", "Bravo", "Related 1", "Charlie"]


async def test_the_same_scene_is_the_last_resort(api):
    genres = ["metal", "folk metal", "romanian metal"]
    api.add(MB, {"artists": [profile(1, "Alpha", genres, "RO")]})
    api.add(MB, {"artists": [
        profile(1, "Alpha", genres), profile(2, "Hardly Played", ["folk metal"]),
        profile(3, "Bravo", ["folk metal"]), profile(4, "Charlie", ["folk metal"]),
    ]})  # fmt: skip
    api.add(LABS, [])
    api.add(LISTENERS, [
        {"artist_mbid": mbid(i), "total_user_count": n}
        for i, n in ((1, 99), (2, 5), (3, 200), (4, 9000))
    ])  # fmt: skip
    api.add(f"{DEEZER}/artist/1/related", {"data": []})
    api.add(
        f"{DEEZER}/search/artist",
        on_deezer("Alpha", "Bravo", "Charlie", "Hardly Played"),
    )

    assert await names() == ["Charlie", "Bravo"]
    query = [r.url.params["query"] for r in api.requests if str(r.url).startswith(MB)]
    assert query[1] == 'tag:("folk metal") AND country:RO'


@pytest.mark.parametrize("down", [MB, LABS, LISTENERS])
async def test_deezer_answers_when_open_data_is_down(known, down):
    api = known([close(2, "Bravo")])
    api._routes[down] = []
    api.add(down, status=503)
    api.add(f"{DEEZER}/artist/1/related", on_deezer("Charlie"))

    assert await names() == ["Charlie"]


async def test_popularity_must_be_known_for_every_artist(known):
    """With the cache of another request, the unknown ones would come first."""
    api = known([close(2, "Bravo"), close(3, "Everybody Knows")], {3: 1_000_000})
    api._routes[LISTENERS] = []
    api.add(LISTENERS, [{"artist_mbid": mbid(2), "total_user_count": 5000}])
    await listenbrainz.get_listeners([mbid(2)])
    api._routes[LISTENERS] = []
    api.add(LISTENERS, status=503)
    api.add(f"{DEEZER}/artist/1/related", on_deezer("Charlie"))

    assert await names() == ["Charlie"]


async def test_the_last_resort_may_fail(api):
    """The playlist is then built with the given artists only."""
    api.add(MB, {"artists": [profile(1, "Alpha", ["folk metal"], "RO")]})
    api.add(MB, status=503)
    api.add(LABS, [])
    api.add(f"{DEEZER}/artist/1/related", {"data": []})

    assert await names() == []


async def test_similar_artists_do_not_need_their_genres(known):
    """MusicBrainz sheds load: what ListenBrainz said is still good."""
    api = known([close(2, "Bravo")])
    api._routes[MB].pop()
    api.add(MB, status=503)

    assert await names() == ["Bravo"]


async def test_slow_open_data_is_not_waited_for(api, monkeypatch):
    async def never(names):
        await asyncio.Event().wait()

    monkeypatch.setattr(similar, "OPEN_DATA_SECONDS", 0.01)
    monkeypatch.setattr(musicbrainz, "find_artist_profiles", never)
    api.add(f"{DEEZER}/artist/1/related", on_deezer("Bravo"))

    assert await names() == ["Bravo"]


async def test_nothing_answers(api):
    api.add("*", status=503)

    with pytest.raises(UpstreamUnavailableError):
        await names()


async def test_nothing_is_requested_without_need(api):
    assert await names(count=0) == []
    api.assert_not_called()


async def test_homonyms(api):
    """The most described one is the most famous."""
    api.add(MB, {"artists": [
        profile(1, "Gala Dinner", METAL), profile(2, "Gala"),
        profile(3, "GALA", ["eurodance"]), profile(4, "Other", (), None, [("Bob", "en")]),
    ]})  # fmt: skip

    found = await musicbrainz.find_artist_profiles(["Gala", "Bob", "Nobody"])

    assert {k: p.mbid for k, p in found.items()} == {"Gala": mbid(3), "Bob": mbid(4)}
    await musicbrainz.find_artist_profiles(["Nobody"])
    assert len(api.requests) == 1


async def test_a_cut_list_does_not_prove_that_an_artist_is_unknown(api):
    api.add(MB, {"artists": [profile(i, f"Queen {i}") for i in range(100)]})
    api.add(MB, {"artists": [profile(1, "Queen")]})

    assert await musicbrainz.find_artist_profiles(["Queen"]) == {}
    assert "Queen" in await musicbrainz.find_artist_profiles(["Queen"])
