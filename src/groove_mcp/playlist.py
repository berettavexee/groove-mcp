"""Playlists, assembled here so that only the result reaches the conversation.

Choosing tracks takes dozens of requests and hundreds of candidates, none of which
the assistant needs to see: it only decides on the songs, the artists or the style.
"""

import asyncio
import csv
import re
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Sequence
from datetime import date
from pathlib import Path
from typing import TypeVar

from . import charts, deezer, genius, http, itunes, musicbrainz, soundiiz
from .cache import cache_only
from .config import music_dir, settings
from .errors import GrooveError, NotFoundError
from .http import time_limit
from .matching import (
    Song,
    is_named,
    is_same_artist,
    is_same_title,
    normalize,
    simpler_name,
    split_precision,
)
from .music import (
    find_page,
    search_deezer_album,
    search_deezer_track,
    suggest_tracks,
)
from .output import prune
from .similar import find_similar_artists
from .versions import (
    has_version,
    is_censored,
    is_imitation,
    is_long,
    is_other_version,
    is_remake,
    is_shorter_twin,
    is_unofficial_edit,
    preference,
    song_keys,
    version_rank,
    without_version,
)

T = TypeVar("T")

CANDIDATES = 50  # top tracks considered per artist
MAX_LISTED = 200  # tracks asked for by name
MAX_ALBUMS = 100  # with two requests for each, or some more
MAX_COPIES = 3  # of the same album
MAX_CHART_TRACKS = 100
CHART_ROUND = 10  # songs dated at once
MIN_SECONDS, MAX_SECONDS = 60, 600  # neither interludes nor whole concerts
BUILD_SECONDS = 45.0  # MCP clients often give up after a minute
MIN_DATING_SECONDS = 15.0  # however long it took to find the artists
ROUND_SECONDS = 5.0  # with less time left, nothing more can be dated
RETRY_SECONDS = 10.0  # with less time left, MusicBrainz has no other chance
IMPORT_SECONDS = 10.0  # to have a link, once the playlist is ready
ENOUGH = 0.9  # of the duration asked for
LOOKAHEAD = 40  # tracks dated in advance, among artists out of the period
SPARE_RATIO = 1.5  # duration dated, compared to the duration needed
DEFAULT_MINUTES = 120
STYLE_PLAYLISTS = 20  # public playlists read to learn about a style
FEW_PLAYLISTS = 5
STYLE_ARTISTS = 60

_ALTERNATE = (
    r"\b(?:live|remix(?:ed)?|karaoke|instrumental|acoustic|demo|a cappella|"
    r"sped up|slowed|nightcore|commentary)\b"
)
# "Song (Live)" or "Song - Remix", but not "Live Forever".
_ALTERNATE_TITLE = re.compile(rf"(?:[(\[]|\s[-–—]\s)[^)\]]*{_ALTERNATE}", re.I)
# Popular tracks are those of the moment: in December, half of them for some artists.
_CHRISTMAS = re.compile(
    r"\b(?:christmas|x-?mas|noël|santa claus|navidad|weihnacht\w*|jingle bells?|"
    r"winter wonderland|let it snow|jingle bell|sleigh ride|silver bells|mistletoe|"
    r"santa (?:baby|tell me)|santa(?:'s| is) coming|(?:dear|hey|hello) santa|"
    r"little drummer boy|frosty the snowman|deck the halls|carol of the bells|"
    r"mon beau sapin|vive le vent|minuit,? chr[eé]tiens?|douce nuit|"
    r"stille nacht|o tannenbaum|noche de paz)\b|"
    # Other songs have these words: "White Silent Night".
    r"(?:^|/ )(?:silent|o,? holy) night\b|クリスマス",
    re.I,
)
_REISSUE = re.compile(
    r"\b(?:remaster\w*|reissue\w*|re-?recorded|anniversary|deluxe|expanded|"
    r"(?:19|20)\d\d version)\b",
    re.I,
)
_LIVE_ALBUM = re.compile(r"\blive (?:at|in|from|on)\b|\bunplugged\b", re.I)
# "12. Artist - Album (1997) (58.20)": the rank, the year and the score of a chart.
_CHART_NOTES = re.compile(r"^\d+[.)]\s+|(?:\s*\(\d+(?:\.\d+)?\))+$")
_CHART_YEAR = re.compile(r"\(((?:19|20)\d\d)\)(?:\s*\(\d+(?:\.\d+)?\))?$")


Pool = tuple[int, list[dict]]  # weight of an artist, and its tracks


def _clock(seconds: int) -> str:
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return (
        f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
    )


def _playable(tracks: list[dict], artist_id: int) -> list[dict]:
    """The artist's own studio tracks, each once, in the given order.

    Among several versions of a track, the most usual one is kept.
    """

    def order(track: dict) -> tuple[float, float]:
        distance, unpopularity = preference(track)
        if is_remake(track["title"]):  # as far from the original as a remix
            distance = max(distance, 2)
        return distance, unpopularity

    keys = [song_keys(track["title"]) for track in tracks]
    without_subtitle = {long: short for short, long in keys if long != short}
    kept: dict[str, dict] = {}
    for track, (key, _) in zip(tracks, keys, strict=True):
        album = (track.get("album") or {}).get("title") or ""
        if (
            track["artist"]["id"] == artist_id  # not a guest on someone else's song
            and track.get("readable") is not False
            and MIN_SECONDS <= track["duration"] <= MAX_SECONDS
            and not _ALTERNATE_TITLE.search(track["title"])
            and not _ALTERNATE_TITLE.search(album)
            and not is_unofficial_edit(track["title"])
            and not is_imitation(track["title"], album)
            and not _LIVE_ALBUM.search(album)
            and not _CHRISTMAS.search(f"{track['title']} / {album}")
        ):
            name = without_subtitle.get(key, key)
            if name not in kept or order(track) < order(kept[name]):
                kept[name] = track  # at the place of the first version
    return list(kept.values())


def _arrange(
    pools: list[Pool], target: float, total: int = 0, late: Sequence[int] = ()
) -> list[dict]:
    """Alternate artists, in proportion to their weight, up to the target duration.

    `total` is the duration of the tracks already in the playlist, and `late` the
    number of turns that each artist has to wait before its first one.

    Each artist has its own pace (its weight) and its own starting point, which
    spreads its tracks evenly over the whole playlist.
    """
    counts = [0] * len(pools)
    late = late or counts.copy()
    chosen: list[dict] = []
    previous = None

    def turn(i: int) -> float:
        return (late[i] + counts[i] + (i + 0.5) / len(pools)) / pools[i][0]

    while ready := [i for i, (_, pool) in enumerate(pools) if counts[i] < len(pool)]:
        i = min([i for i in ready if i != previous] or ready, key=turn)
        track = pools[i][1][counts[i]]
        if total and total + track["duration"] / 2 >= target:
            break  # one more track would lead further from the target
        chosen.append(track)
        total += track["duration"]
        counts[i] += 1
        previous = i
    return chosen


def _successes(answers: list) -> list:
    """Results of a gather, without the anticipated failures unless all failed."""
    for answer in answers:
        if isinstance(answer, BaseException) and not isinstance(answer, GrooveError):
            raise answer
    results = [a for a in answers if not isinstance(a, BaseException)]
    if answers and not results:
        raise answers[0]
    return results


def _save(name: str, tracks: list[dict], isrcs: dict[int, str]) -> Path:
    """Write a CSV file, next to any existing file with the same name."""
    folder = Path(settings.playlist_dir) if settings.playlist_dir else music_dir()
    folder.mkdir(parents=True, exist_ok=True)
    # The name comes from the assistant: it must not lead to another folder.
    stem = " ".join(re.sub(r"[^\w,&'()+-]+", " ", name).split())[:80] or "playlist"
    copy = 1
    while True:
        path = folder / (f"{stem} ({copy}).csv" if copy > 1 else f"{stem}.csv")
        try:
            file = path.open("x", newline="", encoding="utf-8")
        except FileExistsError:
            copy += 1
            continue
        break
    with file:
        writer = csv.writer(file)
        writer.writerow(["title", "artist", "album", "isrc", "duration", "deezer_url"])
        for track in tracks:
            writer.writerow(
                [
                    track["title"],
                    track["artist"]["name"],
                    track["album"]["title"],
                    isrcs.get(track["id"], ""),
                    _clock(track["duration"]),
                    f"https://www.deezer.com/track/{track['id']}",
                ]
            )
    return path


def _to_import(track: dict, isrcs: dict[int, str]) -> dict:
    """What Soundiiz needs to find a track on another service."""
    return prune(
        {
            "title": track["title"],
            "artists": [track["artist"]["name"]],
            "album": track["album"]["title"],
            "isrc": isrcs.get(track["id"]),
        }
    )


def _original_year(deezer_year: int | None, known: int | None, isrc: str) -> int | None:
    """Best estimate of the year of the original release."""
    if known is None:
        known = _isrc_year(isrc)
        # ISRCs are often assigned some months before the release.
        if known and deezer_year and deezer_year - known == 1:
            return deezer_year
    return min((y for y in (deezer_year, known) if y), default=None)


def _isrc_year(isrc: str) -> int | None:
    """Year in which an ISRC was assigned, usually that of the release."""
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", isrc):
        return None
    year = int(isrc[5:7])
    return year + (2000 if 2000 + year <= time.localtime().tm_year else 1900)


def _song(track: dict) -> Song:
    return track["artist"]["name"], track["title"]


async def _years_by_name(
    songs: list[Song], asked: list[Song], answers: dict[Song, int | None]
) -> dict[Song, int | None]:
    """Years of songs that MusicBrainz cannot date, the most doubtful ones first.

    Genius was already asked about some of them, and gave these answers. iTunes allows
    few requests: they are kept for what Genius does not know. The songs that iTunes
    could not be asked about are missing from the result.
    """
    others = set(songs).difference(asked)
    answers = answers | await genius.get_release_years(s for s in songs if s in others)
    years = {song: answers[song] for song in songs if answers.get(song)}
    unknown = [song for song in songs if song not in years]
    return years | await itunes.get_release_years(unknown)


class _Dates:
    """Years of the original releases, looked up only when a period is requested.

    Deezer often gives the date of a reissue. MusicBrainz knows better, and dates many
    tracks at once. Genius and iTunes are as good but take a request per track, so they
    are only asked about the doubtful ones. The last resort is the ISRC, except for
    artists who are older than the period: their old hits are often reissued, so a track
    that nobody could date is not used.
    """

    def __init__(self, since: int | None, until: int | None) -> None:
        self._deadline = http.clock() + BUILD_SECONDS
        self.since = since or 0
        self.until = until or 9999
        self.requested = bool(since or until)
        self.is_down = False  # MusicBrainz, the last time that it was asked
        self.hasty: set[int] = set()  # tracks dated without it, when it was down
        self.given_up: set[int] = set()  # tracks that nobody could date
        self.years: dict[int, int | None] = {}
        self.veterans: set[int] = set()  # artists with albums older than the period

    def begin(self) -> None:
        """Ensure that there is some time to date tracks, even after a slow start."""
        self._deadline = max(self._deadline, http.clock() + MIN_DATING_SECONDS)

    def _time_left(self) -> float:
        return self._deadline - http.clock()

    def is_late(self) -> bool:
        return self._time_left() < ROUND_SECONDS

    def allows(self, track: dict) -> bool:
        """Whether a track is in the period, or may be when it is not dated yet."""
        if track["id"] not in self.years:
            return not (self.is_down and self._is_veteran(track))
        return self.since <= (self.years[track["id"]] or -1) <= self.until

    async def load(self, tracks: list[dict]) -> None:
        """Date tracks, or only some of them when there is no time left."""
        with time_limit(self._time_left()):
            await self._load([t for t in tracks if t["id"] not in self.years])

    async def recall(self, tracks: list[dict]) -> None:
        """Date the tracks that the cache knows all about, without any request."""
        with cache_only():
            await self._load(tracks, only_sure=True)

    async def _identify(
        self, tracks: list[dict]
    ) -> tuple[dict[int, dict], dict[str, int | None]]:
        """What Deezer knows of tracks, then the years that MusicBrainz gives."""
        found = await deezer.get_identities(t["id"] for t in tracks)
        # When it is down, do not wait for it in each round: see `ask_again`.
        return found, {} if self.is_down else await self._ask_musicbrainz(found)

    async def _ask_musicbrainz(
        self, identities: dict[int, dict]
    ) -> dict[str, int | None]:
        with time_limit(self._time_left() / 2):  # the others need time too
            by_isrc, answered = await musicbrainz.get_release_years(
                i["isrc"] for i in identities.values()
            )
        self.is_down = not answered
        return by_isrc

    async def ask_again(self, tracks: list[dict]) -> bool:
        """Give MusicBrainz another chance to date tracks, if there is time.

        It is often saturated for some seconds only. Returns whether it answers now:
        what was decided without it is then forgotten, and is to be loaded again.
        """
        if not (self.is_down and tracks) or self._time_left() < RETRY_SECONDS:
            return False
        ids = {t["id"] for t in tracks}
        with time_limit(self._time_left()):
            await self._ask_musicbrainz(await deezer.get_identities(ids))
        if self.is_down:
            return False
        for track_id in ids & self.hasty:
            del self.years[track_id]
        self.hasty -= ids
        self.given_up -= ids
        return True

    def replace(self, old: dict, new: dict) -> None:
        """Use another version of a track, which has the same original year."""
        self.years.setdefault(new["id"], self.years.get(old["id"]))
        if old["id"] in self.hasty:
            self.hasty.add(new["id"])

    async def _load(self, tracks: list[dict], only_sure: bool = False) -> None:
        # Whatever MusicBrainz says, the songs of the oldest artists are checked with
        # Genius, which only needs their names: there is no need to wait.
        asked = [_song(t) for t in tracks if self._is_veteran(t)]
        (found, by_isrc), answers = await asyncio.gather(
            self._identify(tracks), genius.get_release_years(asked)
        )
        if only_sure or self.is_late():
            tracks = [t for t in tracks if t["id"] in found]
        nothing = {"isrc": "", "year": None}
        identities = {t["id"]: found.get(t["id"], nothing) for t in tracks}

        def is_unsafe(track: dict) -> bool:
            names = f"{track['title']} / {track['album']['title']}"
            known = by_isrc.get(identities[track["id"]]["isrc"])
            return self._is_veteran(track) and not (
                known and not _REISSUE.search(names)
            )

        def doubt(track: dict) -> int:
            year, isrc = (identities[track["id"]][k] for k in ("year", "isrc"))
            if is_unsafe(track):
                return 4
            if by_isrc.get(isrc):
                # MusicBrainz may only know a reissue, which has its own ISRC.
                suspect = self._is_veteran(track) or has_version(track["title"])
                return 1 if suspect else 0
            return 2 if abs((year or 0) - (_isrc_year(isrc) or 0)) <= 1 else 3

        by_name = await _years_by_name(
            [_song(t) for t in sorted(tracks, key=doubt, reverse=True) if doubt(t)],
            asked,
            answers,
        )
        for track in tracks:
            year, isrc = (identities[track["id"]][k] for k in ("year", "isrc"))
            if only_sure and (
                isrc not in by_isrc or (doubt(track) and _song(track) not in by_name)
            ):
                continue  # there is more to learn from a request
            if self.is_down and isrc not in by_isrc:
                self.hasty.add(track["id"])
            named = by_name.get(_song(track))
            known = [y for y in (by_isrc.get(isrc), named) if y]
            if is_unsafe(track) and not named:
                self.years[track["id"]] = None
                self.given_up.add(track["id"])
                continue
            self.years[track["id"]] = _original_year(
                year, min(known, default=None), isrc
            )

    def _is_veteran(self, track: dict) -> bool:
        return track["artist"]["id"] in self.veterans

    async def without_old(self, pools: list[Pool]) -> list[Pool]:
        """Remove the tracks of albums older than the period, a request per artist.

        A track may be older than its album, but never more recent: this spares
        dating one by one the many hits of artists with a long career.
        """
        if not self.since:
            return pools
        answers = await asyncio.gather(
            *(
                deezer.get_artist_albums_data(pool[0]["artist"]["id"], 100)
                for _, pool in pools
            ),
            return_exceptions=True,
        )
        _successes(answers)  # raises when nothing can be done
        kept = []
        for (weight, pool), albums in zip(pools, answers, strict=True):
            old = {
                album["id"]
                for album in ([] if isinstance(albums, GrooveError) else albums["data"])
                if 0 < int((album.get("release_date") or "0")[:4]) < self.since
            }
            if old:
                self.veterans.add(pool[0]["artist"]["id"])
            kept.append((weight, [t for t in pool if t["album"]["id"] not in old]))
        return kept


async def _find_all(
    names: Iterable[str], find: Callable[[str], Awaitable[T]], missing: list[dict]
) -> dict[str, T]:
    """What was found for each name; the failures are added to `missing`."""
    names = list(names)
    answers = await asyncio.gather(*(find(n) for n in names), return_exceptions=True)
    found = {}
    for name, answer in zip(names, answers, strict=True):
        if isinstance(answer, NotFoundError):
            missing.append({"name": name, "did_you_mean": answer.suggestions})
        elif isinstance(answer, GrooveError):
            missing.append({"name": name, "error": str(answer)})
        elif isinstance(answer, BaseException):
            raise answer
        else:
            found[name] = answer
    return found


def _split(text: str) -> tuple[str, str]:
    """Artist, possibly empty, and title of a track written "Artist - Title"."""
    artist, _, title = re.sub(r"\s+[-–—]\s+", "\n", text, count=1).rpartition("\n")
    return artist, title


async def _find_track(text: str) -> dict:
    artist, title = _split(text)
    track = await search_deezer_track(title, artist or None)
    if track.get("readable") is False:
        raise GrooveError("Not available on Deezer in this country")
    return track


async def _find_album(text: str) -> list[dict]:
    """The tracks of an album written "Artist - Title", the most popular ones first."""

    def order(track: dict) -> tuple:
        # Special editions add remixes and live versions, which may be more popular.
        added = version_rank(track["title"]) >= 2
        return track["duration"] < MIN_SECONDS, added, -(track.get("rank") or 0)

    async def load(album: dict) -> list[dict]:
        tracks = (await deezer.get_album_tracks(album["id"], 100))["data"]
        of_album = {"album": {"id": album["id"], "title": album["title"]}}
        playable = [t | of_album for t in tracks if t.get("readable") is not False]
        return sorted(playable, key=order)

    def popularity(tracks: list[dict]) -> int:
        return sum(t.get("rank") or 0 for t in tracks[:5])

    artist, title = _split(_CHART_NOTES.sub("", text))
    dated = _CHART_YEAR.search(text)
    year = int(dated[1]) if dated else None
    # Nearly everyone may listen to the same one, when Deezer has an album twice.
    copies = (await search_deezer_album(title, artist or None, year))[:MAX_COPIES]
    answers = await asyncio.gather(*map(load, copies), return_exceptions=True)
    tracks = max(_successes(answers), key=popularity)
    if not tracks:
        raise GrooveError("Not available on Deezer in this country")
    return tracks


def _keys(track: dict) -> set[tuple[int, str]]:
    """What identifies a song, whatever its version."""
    return {(track["artist"]["id"], key) for key in song_keys(track["title"])}


def _pick(tracks: list[dict], count: int, already: set[tuple[int, str]]) -> list[dict]:
    """The first tracks whose songs are not in `already`, where they are added."""
    picked: list[dict] = []
    for track in tracks:
        if len(picked) < count and already.isdisjoint(_keys(track)):
            already |= _keys(track)
            picked.append(track)
    return picked


async def _suggest_for(missing: list[dict]) -> None:
    """Complete the tracks that are not found, when nothing looks like them.

    This comes after the search of all the tracks, which is more useful.
    """

    async def suggest(item: dict) -> None:
        artist, title = _split(item["name"])
        suggestions, songs = await suggest_tracks(title, artist or None)
        item |= {"did_you_mean": suggestions, "songs_of_artist": songs}

    unclear = [m for m in missing if m.get("did_you_mean") == []]
    await asyncio.gather(*(suggest(item) for item in unclear))


async def _find_artist(name: str) -> dict:
    page, _ = await find_page(name, or_band=True)
    if page is None:
        raise GrooveError("This artist has no page of its own on Deezer")
    return page


async def _pools(
    artists: list[str],
    favorites: list[str],
    exclude: list[str],
    similar: int,
    missing: list[dict],
) -> list[Pool]:
    """Candidate tracks of each artist, the similar ones included."""
    # "Covenant" is the one already chosen with "Covenant (black metal)".
    precise = {normalize(n) for n in artists if split_precision(n)[1]}
    others = [
        n for n in favorites if split_precision(n)[1] or normalize(n) not in precise
    ]
    names = [
        n
        for n in dict.fromkeys((*artists, *others))
        if not any(is_same_artist(n, e) for e in exclude)
    ]
    if not names:
        raise ValueError("Every artist is excluded")
    weights: dict[int, int] = {}
    found_names: dict[int, str] = {}
    for name, artist in (await _find_all(names, _find_artist, missing)).items():
        weight = 2 if any(is_same_artist(name, f) for f in favorites) else 1
        weights[artist["id"]] = max(weight, weights.get(artist["id"], 1))
        found_names[artist["id"]] = artist["name"]
    if not weights:
        return []
    count = max(0, min(similar, 30))
    # The homonyms that were not chosen must not come back as similar artists.
    excluded = {normalize(n) for n in exclude} | precise
    for artist in await find_similar_artists(found_names, excluded, count):
        weights[artist["id"]] = 1

    tops = await asyncio.gather(
        *(deezer.get_artist_top_data(i, CANDIDATES) for i in weights),
        return_exceptions=True,
    )
    _successes(tops)  # raises when nothing can be done
    return [
        (weights[i], _playable(top["data"], i))
        for i, top in zip(weights, tops, strict=True)
        if not isinstance(top, BaseException)
    ]


async def _usual_version(track: dict) -> dict:
    """The version that people know of a long, remixed or censored track, if any."""
    if not (
        is_long(track)
        or is_censored(track)
        or version_rank(track["title"], track["album"]["title"])
    ):
        return track
    title, artist = without_version(track["title"]), track["artist"]
    try:
        found = await search_deezer_track(title, artist["name"])
    except GrooveError:
        return track
    is_better = (
        found["artist"]["id"] == artist["id"]
        and normalize(without_version(found["title"])) == normalize(title)
        and _playable([found], artist["id"])
        and (preference(found) < preference(track) or is_shorter_twin(found, track))
    )
    return found if is_better else track


async def _style_playlists(style: str) -> tuple[list[int], str]:
    """Public playlists named after a style, and the name that they have.

    The search of Deezer is approximate: "muzica de nuntă" (wedding music) finds the
    Portuguese "música de ninar" (lullabies). Only the names that fit are kept.
    """
    best: tuple[list[int], str] = ([], style)
    for name in filter(None, (style, simpler_name(style))):
        found = await deezer.search_data(name, "playlist", 100)
        playlists: dict[int, int] = {}
        for item in found["data"]:
            if 10 <= item["nb_tracks"] <= 1000 and is_named(name, item["title"]):
                playlists.setdefault(item["user"]["id"], item["id"])  # one per person
        if len(playlists) > len(best[0]):
            best = list(playlists.values()), name
        if len(playlists) >= FEW_PLAYLISTS:
            break
    return best


async def _style_pools(style: str, excluded: set[str]) -> tuple[list[Pool], str]:
    """Tracks that people put in their playlists named after a style.

    Those who listen to a style know it better than the genres of any catalog. An
    artist found in a single playlist may be a personal taste: it takes two.
    Also returns what the assistant should know about these playlists.
    """
    playlists, name = await _style_playlists(style)
    samples = await deezer.get_playlist_samples(playlists[:STYLE_PLAYLISTS])
    note = ""
    if name != style:
        note = f'Few public playlists are named "{style}": "{name}" was used instead'
    elif len(playlists) < FEW_PLAYLISTS:
        note = f'Only {len(playlists)} public playlists are named "{style}"'

    artists: Counter[int] = Counter()
    songs: Counter[tuple[int, str]] = Counter()
    pools: dict[int, list[dict]] = {}
    for sample in samples:
        sample = [t for t in sample if normalize(t["artist"]["name"]) not in excluded]
        artists.update({t["artist"]["id"] for t in sample})
        songs.update({(t["artist"]["id"], normalize(t["title"])) for t in sample})
        for track in sample:
            pools.setdefault(track["artist"]["id"], []).append(track)
    shared = [i for i, count in artists.most_common(STYLE_ARTISTS) if count > 1]

    def popularity(track: dict) -> int:
        return songs[track["artist"]["id"], normalize(track["title"])]

    # The same title by someone else is most often a cover.
    owners: dict[str, int] = {}
    for (artist_id, title), _ in songs.most_common():
        owners.setdefault(title, artist_id)
    return [
        (
            1,
            [
                t
                for t in _playable(sorted(pools[i], key=popularity, reverse=True), i)
                if owners[normalize(t["title"])] == i
            ],
        )
        for i in shared
    ], note


async def _find_hit(hit: charts.Hit) -> dict:
    """A song of a chart on Deezer, by its first artist, or by all of them for a duo."""
    *others, last = hit.spellings()
    for artist, title in others:
        try:
            track = await _find_track(f"{artist} - {title}")
        except NotFoundError:
            continue
        # A Latin title is not the one of the chart: it must be the same on Deezer.
        if title == hit.title or is_same_title(title, track["title"]):
            return track
    return await _find_track(" - ".join(last))


async def _chart_tracks(
    place: str,
    exclude: list[str],
    count: int,
    already: set[tuple[int, str]],
    dates: _Dates | None = None,
) -> tuple[list[dict], list[str]]:
    """First songs of a chart, and what the assistant should know about it.

    The next ones replace those that are not on Deezer, or out of the period of `dates`,
    or whose songs are in `already`, where they are added.
    """
    chart = await charts.get_chart(place)
    of = "the world" if place == charts.WORLD else place.upper()
    notes = [f"Charts of the day ({of}): {', '.join(chart.sources)}"]
    if chart.failed:
        notes.append(f"Charts that did not answer: {', '.join(chart.failed)}")
    festive = [
        h for h in chart.hits if any(_CHRISTMAS.search(t) for _, t in h.spellings())
    ]
    if festive:
        notes.append(f"Christmas songs left out of the charts: {len(festive)}")
    hits = [
        (rank, h)
        for rank, h in enumerate(chart.hits, 1)
        if h not in festive
        and not any(is_same_artist(n, e) for n, _ in h.spellings() for e in exclude)
    ]
    tracks: list[dict] = []
    absent: list[str] = []
    refused: list[GrooveError] = []
    late = False
    while hits and len(tracks) < count and not (refused or late):
        needed = count - len(tracks)
        if dates:
            needed = max(needed, CHART_ROUND)  # dating a few songs takes as long as one
        batch, hits = hits[:needed], hits[needed:]
        found = []
        answers = await asyncio.gather(
            *(_find_hit(h) for _, h in batch), return_exceptions=True
        )
        for (rank, hit), answer in zip(batch, answers, strict=True):
            if isinstance(answer, GrooveError) and answer.retryable:
                refused.append(answer)
            elif isinstance(answer, GrooveError):
                # Some songs are only sold in their country.
                why = (
                    "" if isinstance(answer, NotFoundError) else " (not available here)"
                )
                absent.append(f"{rank}. {hit.names[-1]} - {hit.title}{why}")
            elif isinstance(answer, BaseException):
                raise answer
            else:
                found.append(answer)
        if dates:
            await dates.load(found)
            late = dates.is_late()
            found = [t for t in found if t["id"] in dates.years and dates.allows(t)]
        for track in found:
            if len(tracks) < count:
                tracks += _pick([track], 1, already)
    if refused and not tracks:
        raise refused[0]
    if absent:
        notes.append(f"Songs of the charts not found on Deezer: {'; '.join(absent)}")
    if refused:
        notes.append(
            f"Deezer did not answer for {len(refused)} songs of the charts:"
            " ask again in a minute"
        )
    if late and hits and len(tracks) < count:
        notes.append("There was no time to date more songs of the charts: ask again")
    return tracks, notes


async def _fill(
    pools: list[Pool], target: int, total: int, dates: _Dates
) -> tuple[list[dict], str]:
    """Choose tracks of the period. Also returns why there may be too few.

    Dating a track is slow, so only the chosen ones are: those out of the period are
    replaced, until all fit.
    """
    dates.begin()
    pools = await dates.without_old([p for p in pools if p[1]])
    everything = [(weight, pool.copy()) for weight, pool in pools]
    if dates.requested:
        await dates.recall([t for _, pool in pools for t in pool])
        pools = [(w, [t for t in pool if dates.allows(t)]) for w, pool in pools]
    sizes = [len(pool) for _, pool in pools]
    ahead = LOOKAHEAD // max(1, len(pools))
    late = False

    def arrange(ratio: float) -> list[dict]:
        # After a track out of the period, an artist is likely to have others: it
        # loses a turn, so that the replacement comes from someone else.
        left = [
            (pool, len(pool[1]) < size)
            for size, pool in zip(sizes, pools, strict=True)
            if pool[1]
        ]
        return _arrange(
            [p for p, _ in left], target * ratio, total, [o for _, o in left]
        )

    checked: set[int] = set()

    async def use_usual_versions(tracks: list[dict]) -> bool:
        """Replace the versions that few people know. Whether there were any."""
        unchecked = [t for t in tracks if t["id"] not in checked]
        better = await asyncio.gather(*(_usual_version(t) for t in unchecked))
        replaced = {
            old["id"]: new
            for old, new in zip(unchecked, better, strict=True)
            if new is not old
        }
        checked.update(t["id"] for t in (*unchecked, *better))
        for old in unchecked:
            # A remix may be much more recent than the original, to be dated then.
            if old["id"] in replaced and version_rank(old["title"]) < 2:
                dates.replace(old, replaced[old["id"]])
        for _, pool in (*pools, *everything):
            pool[:] = [replaced.get(t["id"], t) for t in pool]
        return bool(replaced)

    while True:
        tracks = arrange(1)
        undated = [t for t in tracks if t["id"] not in dates.years]
        if not dates.requested or not undated:
            if await use_usual_versions(tracks):
                continue  # they are shorter, so there may be room for more
            if total + sum(t["duration"] for t in tracks) < ENOUGH * target:
                # Many tracks may have been left out because MusicBrainz was down.
                first = _arrange(everything, target * SPARE_RATIO, total)
                left_out = [t for t in first if t["id"] not in dates.years]
                hasty = [t for _, p in everything for t in p if t["id"] in dates.hasty]
                if await dates.ask_again(hasty + left_out[:LOOKAHEAD]):
                    pools = [
                        (w, [t for t in pool if dates.allows(t)])
                        for w, pool in everything
                    ]
                    late = dates.is_late()
                    continue
            exhausted = len(tracks) == sum(len(pool) for _, pool in pools)
            return tracks, "Not enough tracks: add artists" if exhausted else ""
        if late:
            # What was found so far is in the cache: the next call goes further.
            pools = [
                (w, [t for t in pool if t["id"] in dates.years]) for w, pool in pools
            ]
            return arrange(1), "Dating tracks takes long: ask again to get more"
        # Many tracks are dated by a single request: provide for some replacements.
        undated = [t for t in arrange(SPARE_RATIO) if t["id"] not in dates.years]
        for size, (_, pool) in zip(sizes, pools, strict=True):
            if len(pool) < size:  # an artist mostly known for another period
                undated += [t for t in pool if t["id"] not in dates.years][:ahead]
        await dates.load(list({t["id"]: t for t in undated}.values()))
        pools = [(w, [t for t in pool if dates.allows(t)]) for w, pool in pools]
        late = dates.is_late()


def _clean(names: list[str] | None) -> list[str]:
    return list(dict.fromkeys(n.strip() for n in names or [] if n.strip()))


async def build(
    *,
    artists: list[str] | None = None,
    tracks: list[str] | None = None,
    albums: list[str] | None = None,
    tracks_per_album: int = 2,
    style: str | None = None,
    chart: str | None = None,
    chart_tracks: int | None = None,
    duration_minutes: int | None = None,
    similar: int | None = None,
    favorites: list[str] | None = None,
    exclude: list[str] | None = None,
    since: int | None = None,
    until: int | None = None,
    name: str | None = None,
    save: bool = True,
    import_to: str | None = None,
) -> dict:
    """Build a playlist from songs, albums, artists, a style or the charts of the day.

    See the `music_playlist_build` tool for the arguments.
    """
    artists, listed, albums = _clean(artists), _clean(tracks), _clean(albums)
    favorites = artists if favorites is None else _clean(favorites)
    style = " ".join((style or "").split())
    place = charts.check_place(chart) if chart and chart.strip() else ""
    if not (artists or favorites or listed or albums or style or place):
        raise ValueError("Provide at least one artist, album, track, style or chart")
    if chart_tracks is not None:
        if not place:
            raise ValueError("`chart_tracks` needs a `chart`")
        chart_tracks = max(1, min(chart_tracks, MAX_CHART_TRACKS))
    if len(listed) > MAX_LISTED:
        raise ValueError(f"Provide at most {MAX_LISTED} tracks")
    if len(albums) > MAX_ALBUMS:
        raise ValueError(f"Provide at most {MAX_ALBUMS} albums")
    if since and until and since > until:
        raise ValueError("`since` must not be later than `until`")
    minutes = DEFAULT_MINUTES if duration_minutes is None else duration_minutes
    target = max(10, min(minutes, 600)) * 60
    if similar is None:
        similar = 0 if style or place else 10
    exclude = _clean(exclude)
    dates = _Dates(since, until)
    missing: list[dict] = []
    notes = []

    found = await _find_all(listed, _find_track, missing)
    await _suggest_for(missing)
    chosen = list({t["id"]: t for t in found.values()}.values())
    already = {key for t in chosen for key in _keys(t)}
    for album in (await _find_all(albums, _find_album, missing)).values():
        chosen += _pick(album, max(1, tracks_per_album), already)
    hits: list[dict] = []
    if place:
        # Without a number, a song lasts about 3 minutes: this leaves some spare ones.
        count = chart_tracks or target // 120 + 5
        if dates.requested and not chart_tracks:
            count = charts.SIZE * len(charts.SOURCES)  # most may be out of the period
        known = already if chart_tracks else already.copy()
        period = dates if chart_tracks and dates.requested else None
        dates.begin()
        try:
            hits, about = await _chart_tracks(place, exclude, count, known, period)
        except GrooveError as exc:
            missing.append({"name": f"chart {place}", "error": str(exc)})
        else:
            notes += about
        if chart_tracks:
            if len(hits) < chart_tracks:
                notes.append(f"Only {len(hits)} songs of the charts are suitable")
            chosen += hits
    if dates.requested:
        dates.begin()
        await dates.load(chosen)
        if any(t["id"] not in dates.years for t in chosen):
            notes.append("Some tracks are not dated yet: ask again to check them")
    left_out = []
    if chosen and duration_minutes is not None:
        # Those out of the period are the first to go, then the last ones.
        ranked = sorted(chosen, key=lambda t: not dates.allows(t))
        kept = {t["id"] for t in _arrange([(1, ranked)], target)}
        left_out = [t for t in chosen if t["id"] not in kept]
        chosen = [t for t in chosen if t["id"] in kept]
    outside = [t for t in chosen if not dates.allows(t)]
    kept = {t["id"] for t in chosen}
    others = {
        t["id"]: f"{t['artist']['name']} - {t['title']}"
        for text, t in found.items()
        if t["id"] in kept and is_other_version(t, _split(text)[1])
    }
    if others:
        names = "; ".join(others.values())
        notes.append(f"The usual version was not found, another one is used: {names}")

    pools = []
    if artists or favorites:
        pools = await _pools(artists, favorites, exclude, similar, missing)
    if style:
        try:
            of_style, note = await _style_pools(style, {normalize(n) for n in exclude})
        except GrooveError as exc:
            missing.append({"name": style, "error": str(exc)})
        else:
            if not of_style:
                error = (
                    "Too few public playlists have this name:"
                    " try a broader or more common one, or give artists"
                )
                missing.append({"name": style, "error": error})
            elif note:
                notes.append(note)
            named = {pool[0]["artist"]["id"] for _, pool in pools if pool}
            pools += [
                p for p in of_style if p[1] and p[1][0]["artist"]["id"] not in named
            ]
    if hits and not chart_tracks:
        keys = {key for t in hits for key in _keys(t)}
        pools = [
            (weight, [t for t in pool if keys.isdisjoint(_keys(t))])
            for weight, pool in pools
        ]
        # In the order of the charts, for half of the time if there are artists.
        pools.append((max(1, sum(weight for weight, _ in pools)), hits))
    if pools:
        pools = [
            (weight, [t for t in pool if already.isdisjoint(_keys(t))])
            for weight, pool in pools
        ]
        total = sum(t["duration"] for t in chosen)
        added, shortage = await _fill(pools, target, total, dates)
        chosen += added
        total += sum(t["duration"] for t in added)
        if shortage and total < ENOUGH * target:
            if dates.given_up:
                shortage = "Some tracks could not be dated: ask again in a minute"
            notes.append(shortage)
    if not chosen:
        if errors := [m["error"] for m in missing if "error" in m]:
            raise GrooveError(errors[0])
        if missing:
            hints = [s for m in missing for s in m["did_you_mean"]]
            songs = [s for m in missing for s in m.get("songs_of_artist", [])]
            names = ", ".join(m["name"] for m in missing)
            raise NotFoundError(f"Not found on Deezer: {names}", hints, songs)
        raise NotFoundError("No playable track matches this request on Deezer")
    if dates.is_down or dates.hasty:
        notes.append("MusicBrainz is unavailable: some years may be those of reissues")

    subject = [style] if style else artists[:1]
    if place and not subject:
        size = [str(chart_tracks)] if chart_tracks else []
        subject = ["top", *size, place.upper(), date.today().isoformat()]
    name = (name or "").strip() or " ".join(["Playlist", *subject])
    file, links = None, []
    if save or import_to:
        isrcs = {t["id"]: t["isrc"] for t in chosen if t.get("isrc")}
        others = await deezer.get_identities(
            t["id"] for t in chosen if t["id"] not in isrcs
        )
        isrcs |= {track_id: i["isrc"] for track_id, i in others.items()}
    if save:
        try:
            file = str(_save(name, chosen, isrcs))
        except OSError as exc:
            notes.append(f"The file could not be written: {exc.strerror}")
    if import_to:
        try:
            with time_limit(IMPORT_SECONDS):
                links = await soundiiz.create_import_links(
                    name, [_to_import(t, isrcs) for t in chosen], import_to
                )
        except GrooveError as exc:
            notes.append(f"No import link: {exc}")

    def describe(track: dict) -> str:
        details = [_clock(track["duration"]), str(dates.years.get(track["id"]) or "")]
        return (
            f"{track['artist']['name']} - {track['title']}"
            f" ({', '.join(d for d in details if d)})"
        )

    return prune(
        {
            "name": name,
            "duration": _clock(sum(t["duration"] for t in chosen)),
            "track_count": len(chosen),
            "file": file,
            "import_links": links,
            "tracks": [describe(t) for t in chosen],
            "tracks_per_artist": dict(
                Counter(t["artist"]["name"] for t in chosen).most_common()
            )
            if artists or favorites
            else None,
            "outside_period": [describe(t) for t in outside],
            "left_out": [describe(t) for t in left_out],
            "not_found": missing,
            "notes": notes,
        }
    )
