"""Similar artists, from the open data of ListenBrainz and MusicBrainz.

ListenBrainz knows which artists are played in the same sessions. This is enough for
most of them, once corrected for popularity: everybody listens to the Beatles, fans of
X JAPAN included. Deezer answers for the artists that ListenBrainz hardly knows.
"""

import asyncio
import logging
import math
import re
from collections import Counter
from itertools import zip_longest
from statistics import median

from . import deezer, listenbrainz, musicbrainz
from .cache import fetch_each
from .errors import GrooveError, NotFoundError
from .matching import normalize, words
from .music import find_deezer_artist
from .musicbrainz import ArtistProfile

logger = logging.getLogger(__name__)

CANDIDATES = 50  # similar artists considered for each artist
MAX_PROFILES = 160
SPARE = 3  # some artists are not on Deezer
WELL_KNOWN = 30  # with fewer similar artists, those of ListenBrainz are unreliable
ENOUGH_GENRES = 5  # with fewer genres, the lack of a common one means nothing
USUAL_LISTENERS = 1000  # keeps artists with a handful of listeners from coming first
MIN_LISTENERS = 30
# Sessions in common for each listener. The guests of an album, hardly played otherwise,
# have 0.2 to 1.5 of them; most of the other artists have less than 0.1.
GUEST = 0.15
# How much the genres change the order of ListenBrainz, measured on 36 artists.
RELIABLE_VOTES = 8  # with fewer votes, the genres of an artist count less
MIN_LIKENESS = 0.15  # added to all, so that an artist without common genre is kept
FIRST_RANKS = 6  # among which the genres matter more than the rank

OPEN_DATA_SECONDS = 15.0  # MusicBrainz is often saturated

# Tags that are not genres, or too vague to look for artists.
_NATIONALITIES = frozenset(
    """american australian belgian brazilian british canadian dutch english finnish
    french german greek hungarian italian japanese korean mexican norwegian polish
    portuguese romanian russian spanish swedish taiwanese turkish uk usa france
    japan""".split()
)
_VAGUE = frozenset(
    (
        "alternative,alternative rock,classical,dance,electronic,folk,hip hop,indie,"
        "indie rock,jazz,metal,pop,pop rock,rock,soundtrack,world"
    ).split(",")
)
_NOT_GENRE = re.compile(
    r"fixme|label|seen live|vocal|producer|composer|singer|songwriter|guitarist|"
    r"favou?rite|special purpose|\d{2}s?$",
    re.I,
)


def _genres(profile: ArtistProfile | None) -> set[str]:
    return {
        tag
        for tag in (profile.tags if profile else {})
        if not _NOT_GENRE.search(tag) and not _NATIONALITIES.issuperset(words(tag))
    }


def _is_vague(genre: str) -> bool:
    """Whether a genre is too broad to look for artists: "metal", "french metal"."""
    return " ".join(w for w in words(genre) if w not in _NATIONALITIES) in _VAGUE


def _is_intruder(genres: set[str], other: ArtistProfile, is_guest: bool) -> bool:
    """Whether an artist is played with another one without being similar.

    Around an artist with few genres, those who have none are often good: MusicBrainz
    describes the whole scene poorly.
    """
    if len(genres) < ENOUGH_GENRES:
        return False
    theirs = _genres(other)
    return not genres & theirs if theirs else is_guest


def _likeness(mine: dict[str, int], theirs: dict[str, int]) -> float | None:
    """How much two artists have the same genres, from 0 to 1, if they have any."""
    if not mine or not theirs:
        return None
    common = sum(math.sqrt(mine[g] * theirs[g]) for g in mine.keys() & theirs.keys())
    return common / math.sqrt(sum(mine.values()) * sum(theirs.values()))


def _sort_by_genres(
    artist: ArtistProfile, others: list[ArtistProfile]
) -> list[ArtistProfile]:
    """Bring forward the artists who have the same genres, according to the votes.

    Tags are many and noisy, but not their votes: "house" has 22 of them for Daft Punk,
    and hardly any for Kendrick Lamar. Those without enough votes are deemed average.
    """

    def votes(profile: ArtistProfile) -> dict[str, int]:
        return {genre: profile.tags[genre] for genre in _genres(profile)}

    mine = votes(artist)
    theirs = [votes(o) for o in others]
    likeness = [_likeness(mine, v) for v in theirs]
    average = median([x for x in likeness if x is not None] or [0])

    def interest(rank: int) -> float:
        value = likeness[rank]
        if value is None:
            value = average
        trust = 1.0
        for genres in (mine, theirs[rank]):
            trust *= min(1, sum(genres.values()) / RELIABLE_VOTES)
        value = trust * value + (1 - trust) * average
        return (MIN_LIKENESS + value) / (FIRST_RANKS + rank)

    return [others[i] for i in sorted(range(len(others)), key=interest, reverse=True)]


async def _played_together(mbid: str) -> tuple[list[ArtistProfile], set[str]]:
    """Artists played with this one more than their popularity explains.

    Empty when ListenBrainz does not know enough about this artist. Also returns the
    MBIDs of those who are hardly played without this artist.
    """
    others = await listenbrainz.get_similar_artists(mbid, 100)
    if len(others) < WELL_KNOWN:
        return [], set()
    listeners = await listenbrainz.get_listeners(a.artist_mbid for a in others)
    if len(listeners) < len(others):  # the most famous artists would come first
        return [], set()

    def closeness(other: listenbrainz.ListenBrainzSimilarArtist) -> float:
        usual = listeners.get(other.artist_mbid, 0) + USUAL_LISTENERS
        return (other.score or 0) / math.sqrt(usual)

    others.sort(key=closeness, reverse=True)
    similar = [
        ArtistProfile(mbid=a.artist_mbid, name=a.name) for a in others[:CANDIDATES]
    ]
    guests = {
        a.artist_mbid
        for a in others
        if (a.score or 0) > GUEST * listeners.get(a.artist_mbid, math.inf)
    }
    return similar, guests


async def _same_scene(artist: ArtistProfile) -> list[ArtistProfile]:
    """Artists with the same genres in the same country, if they can be found."""
    try:
        async with asyncio.timeout(OPEN_DATA_SECONDS):
            return await _search_scene(artist)
    except (TimeoutError, GrooveError) as exc:
        logger.warning("Nothing is similar to %s: %r", artist.name, exc)
        return []


async def _search_scene(artist: ArtistProfile) -> list[ArtistProfile]:
    """Artists with the same genres in the same country, the most played first."""
    genres = {g for g in _genres(artist) if not _is_vague(g)}
    if not genres or not artist.country:
        return []
    others = await musicbrainz.search_artists_by_genre(genres, artist.country)
    listeners = await listenbrainz.get_listeners(o.mbid for o in others)

    def interest(other: ArtistProfile) -> float:
        return len(genres.intersection(other.tags)) * math.log(listeners[other.mbid])

    known = [
        o
        for o in others
        if o.mbid != artist.mbid and listeners.get(o.mbid, 0) >= MIN_LISTENERS
    ]
    return sorted(known, key=interest, reverse=True)[:CANDIDATES]


class _OpenData:
    """Similar artists by Deezer ID, filled as ListenBrainz and MusicBrainz answer."""

    def __init__(self, names: dict[int, str]) -> None:
        self._names = names
        self.artists: dict[int, ArtistProfile] = {}
        self.similar: dict[int, list[ArtistProfile]] = {}
        self._guests: dict[int, set[str]] = {}

    async def load(self) -> None:
        found = await musicbrainz.find_artist_profiles(self._names.values())
        self.artists = {i: found[n] for i, n in self._names.items() if n in found}

        async def load_similar(artist_id: int) -> None:
            similar, guests = await _played_together(self.artists[artist_id].mbid)
            if similar:
                self.similar[artist_id] = similar
                self._guests[artist_id] = guests

        await fetch_each(self.artists, load_similar)
        await self._use_genres()

    async def _use_genres(self) -> None:
        # The closest artists of each one come first, if there are too many of them.
        levels = zip_longest(*self.similar.values())
        mbids = dict.fromkeys(o.mbid for level in levels for o in level if o)
        profiles = await musicbrainz.get_artist_profiles(list(mbids)[:MAX_PROFILES])
        for artist_id, similar in self.similar.items():
            genres = _genres(self.artists[artist_id])
            guests = self._guests[artist_id]
            kept = [
                profiles.get(o.mbid, o)
                for o in similar
                if o.mbid not in profiles
                or not _is_intruder(genres, profiles[o.mbid], o.mbid in guests)
            ]
            self.similar[artist_id] = _sort_by_genres(self.artists[artist_id], kept)


async def _on_deezer(artist: ArtistProfile) -> dict | None:
    """The same artist on Deezer, which has "Fairuz" rather than "فيروز"."""
    names = [artist.name, *artist.aliases]
    latin = [n for n in names if re.search("[a-z]", normalize(n))]
    for name in dict.fromkeys([*latin[:2], artist.name]):
        try:
            return await find_deezer_artist(name)
        except NotFoundError:
            continue
        except GrooveError:
            break
    return None


async def _related_on_deezer(artist_ids: list[int]) -> dict[int, list[dict]]:
    async def fetch(artist_id: int) -> list[dict]:
        return (await deezer.get_artist_related(artist_id, CANDIDATES))["data"]

    return await fetch_each(artist_ids, fetch)


async def find_similar_artists(
    names: dict[int, str], excluded: set[str], count: int
) -> list[dict]:
    """Deezer artists similar to the given ones, first those close to several of them.

    Args:
        names: Names of the given artists, by Deezer ID.
        excluded: Normalized names of the artists to leave out.
        count: Maximum number of artists.
    """
    if not count or not names:
        return []
    open_data = _OpenData(names)
    try:
        async with asyncio.timeout(OPEN_DATA_SECONDS):
            await open_data.load()
    except (TimeoutError, GrooveError) as exc:
        logger.warning("Similar artists may come from Deezer only: %r", exc)

    scores: Counter[int] = Counter()  # by Deezer ID
    found: dict[int, dict] = {}

    def add(artist: dict, score: float) -> bool:
        if artist["id"] in names or normalize(artist["name"]) in excluded:
            return False
        found[artist["id"]] = artist
        scores[artist["id"]] += score
        return True

    similar = {i: s for i, s in open_data.similar.items() if s}
    if others := [i for i in names if i not in similar]:
        try:
            related = await _related_on_deezer(others)
        except GrooveError:
            if not similar:
                raise
            related = {}
        for artist_id in others:
            for rank, artist in enumerate(related.get(artist_id, []), 1):
                add(artist, 1 / rank)
            if not related.get(artist_id) and artist_id in open_data.artists:
                similar[artist_id] = await _same_scene(open_data.artists[artist_id])

    open_scores: Counter[str] = Counter()  # by MBID
    profiles: dict[str, ArtistProfile] = {}
    for artists in similar.values():
        for rank, other in enumerate(artists, 1):
            profiles[other.mbid] = other
            open_scores[other.mbid] += 1 / rank
    best = [(profiles[mbid], score) for mbid, score in open_scores.most_common()]
    resolved = 0  # whatever Deezer has already found for the other artists
    while best and resolved < count:
        batch, best = best[: count + SPARE], best[count + SPARE :]
        for (_, score), artist in zip(
            batch, await asyncio.gather(*(_on_deezer(o) for o, _ in batch)), strict=True
        ):
            if artist and add(artist, score):
                resolved += 1
    return [found[i] for i, _ in scores.most_common(count)]
