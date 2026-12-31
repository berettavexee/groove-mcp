"""Cross-catalog lookups: one call, one merged answer.

Deezer finds the item, then its ISRC or barcode leads to the exact same item in
MusicBrainz, which gives credits, genres and links to the other sources.

Only the main source is mandatory: any other failure is reported under `sources`
instead of failing the whole lookup.
"""

import asyncio
import re
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from . import (
    coverart,
    deezer,
    genius,
    listenbrainz,
    lrclib,
    musicbrainz,
    wikipedia,
)
from .config import settings
from .errors import MAX_SUGGESTIONS, GrooveError, NotFoundError
from .http import give_up, give_up_after, time_limit
from .matching import (
    credit_similarity,
    has_unusual_capitals,
    in_other_alphabet,
    is_described,
    is_led_by,
    is_other_name,
    main_title,
    name_similarity,
    normalize,
    resembles,
    similarity,
    split_precision,
    track_score,
    words,
)
from .musicbrainz import credit_name
from .output import prune
from .versions import (
    is_censored,
    is_imitation,
    is_other_version,
    is_shorter_twin,
    preference,
    song_key,
    version_rank,
    without_version,
)

T = TypeVar("T")

MIN_SCORE = 0.6
CANDIDATES = 15
TRACK_CANDIDATES = 30  # some hits have dozens of versions
TOP_TRACKS = 50  # of an artist, when the search only finds another version of a song
# "Bob Marley" has a page with 500 times fewer fans than "Bob Marley & The Wailers".
BAND_FANS = 100
NOTABLE_FANS = 100  # a homonym with fewer fans than this ratio is not worth a word
MAX_HOMONYMS = 5  # listed with an artist
MAX_CHECKED = 3  # homonyms on MusicBrainz, with a request for each
HOMONYM_SECONDS = 6.0
MAX_BIOGRAPHY = 1500  # characters
MAX_SONGS = 10  # of an artist, when a title is not found
SUGGESTION_SECONDS = 8.0
STAND_IN_SECONDS = 8.0  # for ListenBrainz, when MusicBrainz does not answer
STAND_IN_SONGS = 3  # tried to find an artist there
_NOT_STUDIO = re.compile(r"\b(?:best of|greatest hits|live (?:at|in|from))\b", re.I)


class _Sources:
    """Runs optional lookups, remembering what each source answered."""

    def __init__(self) -> None:
        self.status: dict[str, str] = {}
        self.suggestions: list[str] = []

    async def run(self, name: str, call: Awaitable[T]) -> T | None:
        try:
            result = await call
        except NotFoundError as exc:
            self.status[name] = f"not found: {exc.reason}"
            self.suggestions += exc.suggestions
            return None
        except (GrooveError, ValueError) as exc:
            self.status[name] = f"error: {exc}"
            return None
        self.status[name] = "ok" if result not in (None, []) else "not found"
        return result

    def failed(self, name: str) -> bool:
        """Whether a source did not answer, unlike one that found nothing."""
        return self.status.get(name, "").startswith("error")

    def not_found(self, kind: str) -> NotFoundError:
        details = "; ".join(f"{k}: {v}" for k, v in self.status.items())
        return NotFoundError(f"{kind} not found ({details})", self.suggestions)


def _best(items: list[T], score: Callable[[T], float]) -> T | None:
    best = max(items, key=score, default=None)
    return best if best is not None and score(best) >= MIN_SCORE else None


def _quote(text: str) -> str:
    """Quote a value for the search syntaxes of Deezer and MusicBrainz."""
    return '"' + text.replace("\\", " ").replace('"', " ").strip() + '"'


def _suggest(found: list[dict], title: str, artist: str | None) -> list[str]:
    """Tracks or albums of a search sharing the title or the artist asked for."""
    similar = [
        i
        for i in found
        if (
            resembles(title, i["title"])
            or (artist and resembles(artist, i["artist"]["name"]))
            # "Title - Artist", the wrong way round
            or (
                artist
                and resembles(artist, i["title"])
                and resembles(title, i["artist"]["name"])
            )
        )
        and (
            is_imitation(title)
            or not is_imitation(i["title"], (i.get("album") or {}).get("title") or "")
        )
    ]
    # One version of each is enough.
    songs = {(song_key(i["title"]), i["artist"]["name"]): i for i in reversed(similar)}
    return [_describe(i) for i in similar if i in songs.values()]


def _describe(track: dict) -> str:
    return f"{track['title']} by {track['artist']['name']}"


def _names(items: list[dict] | None) -> list[str]:
    return [i["name"] for i in items or [] if i.get("name")]


def _positive(value: Any) -> Any:
    """Deezer uses 0 for unknown numbers, such as the BPM."""
    return value or None


# --- Tracks ---


def _choose_track(tracks: list[dict], title: str, artist: str | None) -> dict | None:
    """The track with this title, in the version asked for or else the usual one."""

    song = without_version(title)
    # Deezer has both "Bitter Sweet Symphony" and "Bittersweet Symphony (live)": titles
    # that only differ by their spaces are the same song, as close as the closest one.
    closeness: dict[str, float] = {}

    def spelling(track: dict) -> str:
        return normalize(without_version(track["title"])).replace(" ", "")

    for track in tracks:
        close = similarity(song, without_version(track["title"]))
        closeness[spelling(track)] = max(close, closeness.get(spelling(track), 0))

    def by_band(track: dict) -> bool:
        return bool(artist and is_led_by(artist, track["artist"]["name"]))

    def score(track: dict) -> float:
        by = 1.0
        if artist and not by_band(track):
            name = track["artist"]["name"]
            by = 0 if is_other_name(artist, name) else name_similarity(artist, name)
        return min(closeness[spelling(track)], by)

    def rank(track: dict) -> tuple:
        distance, unpopularity = preference(track, title)
        if by_band(track):  # the exact name is safer, unless hardly anyone plays it
            unpopularity /= 2
        return track.get("readable") is False, distance, unpopularity

    best = max(map(score, tracks), default=0)
    if best < MIN_SCORE:
        return None
    versions = sorted((t for t in tracks if score(t) > best - 0.01), key=rank)
    usual = versions[0]
    twins = (
        t
        for t in versions
        if t.get("readable") is not False and is_shorter_twin(t, usual)
    )
    return next(twins, usual)


async def search_deezer_track(title: str, artist: str | None) -> dict:
    """Best match for a track, as found in search results (ISRC included)."""
    homonym = None
    if artist and split_precision(artist)[1]:
        try:
            page, chosen = await find_page(artist)
        except GrooveError:
            page = None  # the title may be enough
        if page and chosen:
            artist, homonym = page["name"], page["id"]
    queries = [f"{artist} {title}" if artist else title]
    if artist:
        queries.insert(0, f"artist:{_quote(artist)} track:{_quote(title)}")
    tracks: list[dict] = []
    found = None
    for query in queries:
        results = (await deezer.search_data(query, "track", TRACK_CANDIDATES))["data"]
        tracks += [t for t in results if homonym in (None, t["artist"]["id"])]
        found = _choose_track(tracks, title, artist)
        if found and not (is_other_version(found, title) or is_censored(found)):
            break  # else, the next search may know the original
    if found is None and (simple := main_title(title)) != title:
        # Deezer may find nothing at all because of "(feat. Someone)".
        query = f"{artist} {simple}" if artist else simple
        results = (await deezer.search_data(query, "track", TRACK_CANDIDATES))["data"]
        tracks += [t for t in results if homonym in (None, t["artist"]["id"])]
        found = _choose_track(tracks, title, artist)
    if found is None:
        raise NotFoundError("No matching Deezer track", _suggest(tracks, title, artist))
    if artist and is_other_version(found, title):
        # The search does not know every track: the original may still be a popular one.
        try:
            top = await deezer.get_artist_top_data(found["artist"]["id"], TOP_TRACKS)
        except GrooveError:
            return found
        found = _choose_track([*tracks, *top["data"]], title, artist) or found
    return found


async def _transcriptions(title: str, artist: str | None) -> list[str]:
    """Tracks of Deezer whose title is in another alphabet, as ListenBrainz knows it.

    For example "Искала" by "Земфира", for "Iskala" by "Zemfira".
    """
    names = {
        (r["recording_name"], r["artist_credit_name"])
        for r in await listenbrainz.search_recordings(f"{artist or ''} {title}", 5)
        if in_other_alphabet(title, r["recording_name"])
        and (
            not artist
            or in_other_alphabet(artist, r["artist_credit_name"])
            or resembles(artist, r["artist_credit_name"])
        )
    }

    async def find(title: str, artist: str) -> dict | None:
        try:
            return await search_deezer_track(title, artist)
        except NotFoundError:  # "Zемфира", with a Latin letter, is "Земфира" on Deezer
            tracks = await deezer.search_data(title, "track", TRACK_CANDIDATES)
            return _choose_track(tracks["data"], title, artist)

    found = await asyncio.gather(*(find(*name) for name in sorted(names)))
    return [_describe(track) for track in found if track]


async def _same_title(title: str) -> list[str]:
    """Tracks that Deezer finds by their title only, those in another alphabet first.

    Its search knows many transcriptions: "Gruppa krovi" finds "Группа крови".
    """
    tracks = (await deezer.search_data(title, "track", CANDIDATES))["data"]
    others = [t for t in tracks if in_other_alphabet(title, t["title"])]
    return [_describe(t) for t in others] + _suggest(tracks, title, None)


async def _songs(artist: str, title: str) -> list[str]:
    """Popular songs of an artist, first those that may be a transcription."""
    found, _ = await find_page(artist, or_band=True)
    if found is None:
        return []
    top = (await deezer.get_artist_top_data(found["id"], 50))["data"]
    songs = {song_key(t["title"]): without_version(t["title"]) for t in reversed(top)}
    names = sorted(
        reversed(songs.values()), key=lambda name: not in_other_alphabet(title, name)
    )
    return names[:MAX_SONGS]


async def suggest_tracks(title: str, artist: str | None) -> tuple[list[str], list[str]]:
    """Look further for what was meant by a title that nothing resembles.

    The title may be a transcription, be by someone else, or not exist at all. Returns
    some tracks, and songs of the artist when none of these tracks is convincing.
    """

    async def optional(call: Awaitable[list[str]]) -> list[str]:
        try:
            return await call
        except GrooveError:
            return []

    async def nothing() -> list[str]:
        return []

    with time_limit(SUGGESTION_SECONDS):
        transcriptions, same_title, songs = await asyncio.gather(
            optional(_transcriptions(title, artist)),
            optional(_same_title(title)) if artist else nothing(),
            optional(_songs(artist, title)) if artist else nothing(),
        )
    suggestions = transcriptions + same_title
    if suggestions and in_other_alphabet(title, suggestions[0]):
        songs = []  # maybe those of a homonym
    return list(dict.fromkeys(suggestions))[:MAX_SUGGESTIONS], songs


async def _find_deezer_track(title: str, artist: str | None) -> dict:
    found = await search_deezer_track(title, artist)
    return await deezer.get_track_data(found["id"])


async def _find_recording(
    title: str | None, artist: str | None, isrc: str | None
) -> musicbrainz.MusicBrainzRecording:
    """Find a recording by ISRC, else by name, and load its credits."""
    found = None
    if isrc:
        try:
            candidates = await musicbrainz.get_recordings_by_isrc(isrc)
        except NotFoundError:
            candidates = []
        found = (
            max(candidates, key=lambda r: similarity(title, r.title) if title else 0)
            if candidates
            else None
        )
    if found is None and title and artist:
        result = await musicbrainz.search_recordings(
            f"recording:{_quote(title)} AND artist:{_quote(artist)}", CANDIDATES
        )
        found = _best(
            result.recordings or [],
            lambda r: track_score(title, artist, r.title, credit_name(r.artist_credit)),
        )
    if found is None:
        raise NotFoundError("No matching MusicBrainz recording")
    return await musicbrainz.get_recording(found.id)


async def lookup_track(
    title: str | None = None,
    artist: str | None = None,
    isrc: str | None = None,
    lyrics: bool = False,
) -> dict:
    """Merge everything known about a track.

    Args:
        title: Track title; required without an ISRC.
        artist: Artist name, strongly advised with a title.
        isrc: ISRC code, the most reliable way to identify a track.
        lyrics: Include the full plain-text lyrics, not only their availability.
    """
    if not isrc and not title:
        raise ValueError("Provide a title (ideally with an artist) or an ISRC")

    sources = _Sources()
    track = await sources.run(
        "deezer",
        deezer.get_track_by_isrc(isrc)
        if isrc
        else _find_deezer_track(title or "", artist),
    )
    if track:
        title = track.get("title") or title
        artist = (track.get("artist") or {}).get("name") or artist
        isrc = track.get("isrc") or isrc
    track = track or {}
    album_ref = track.get("album") or {}

    async def skipped() -> None:
        return None

    album, recording, words = await asyncio.gather(
        sources.run("deezer_album", deezer.get_album_data(album_ref["id"]))
        if album_ref.get("id")
        else skipped(),
        sources.run("musicbrainz", _find_recording(title, artist, isrc)),
        sources.run(
            "lrclib",
            lrclib.get_lyrics(title, artist, duration=track.get("duration")),
        )
        if title and artist
        else skipped(),
    )
    if not track and recording is None:
        error = sources.not_found("Track")
        if title and not error.suggestions:
            error = NotFoundError(error.reason, *await suggest_tracks(title, artist))
        raise error

    album = album or {}
    mb = recording.model_dump() if recording else {}
    if words is None and mb and not track:  # unknown to Deezer: names come from MB
        title, artist = mb["title"], credit_name(mb["artist_credit"])
        words = await sources.run("lrclib", lrclib.get_lyrics(title, artist or ""))
    releases = mb.get("releases") or [{}]
    # The same recording is on many albums: use the one Deezer mentions.
    if album_ref.get("title"):
        releases = [
            _best(releases, lambda r: similarity(album_ref["title"], r.get("title")))
            or {}
        ]
    length = mb.get("length")

    return prune(
        {
            "title": title or mb.get("title"),
            "artist": artist or credit_name(mb.get("artist_credit")),
            "contributors": _names(track.get("contributors"))[1:],
            "album": album_ref.get("title") or releases[0].get("title"),
            "album_type": album.get("record_type") or releases[0].get("type"),
            "track_position": track.get("track_position"),
            "duration_seconds": track.get("duration")
            or (round(length / 1000) if length else None),
            "isrc": isrc,
            "release_date": track.get("release_date"),
            "first_release_date": mb.get("first_release_date"),
            "label": album.get("label"),
            "genres": mb.get("genres")
            or _names((album.get("genres") or {}).get("data")),
            "bpm": _positive(track.get("bpm")),
            "explicit": track.get("explicit_lyrics"),
            "deezer_rank": track.get("rank"),
            "credits": mb.get("credits"),
            "cover_url": album.get("cover_xl") or album_ref.get("cover_xl"),
            "lyrics": {
                "lrclib_id": words.id,
                "instrumental": words.instrumental,
                "synced_available": bool(words.synced_lyrics),
                "text": words.plain_lyrics if lyrics else None,
            }
            if words
            else None,
            "ids": {
                "deezer_track": track.get("id"),
                "deezer_album": album_ref.get("id"),
                "deezer_artist": (track.get("artist") or {}).get("id"),
                "musicbrainz_recording": mb.get("id"),
                "musicbrainz_release_group": releases[0].get("release_group_mbid"),
                "musicbrainz_artists": [
                    c["mbid"] for c in mb.get("artist_credit") or []
                ],
            },
            "deezer_url": track.get("link"),
            "sources": sources.status,
        }
    )


# --- Albums ---


def _simple_title(title: str) -> str:
    """Album title without quotes, nor the translation that some people add to it.

    For example "All Born Screaming / Todos Nacen Gritando".
    """
    return main_title(title).replace('"', " ").split(" / ")[0].strip() or title


def _album_score(album: dict, title: str, artist: str | None) -> float:
    """Score an album, preferring the edition asked for, or else the original one."""
    simple = _simple_title(title)
    # The catalog may have "WHAT WE DREW 우리가 그려왔던", without the brackets.
    spellings = title, simple, " ".join(words(title))
    score = max(track_score(t, None, album["title"], None) for t in spellings)
    if artist:
        name = album["artist"]["name"]
        by = 0 if is_other_name(artist, name) else credit_similarity(artist, name)
        score = min(score, by)
    if words(album["title"]) != words(title):
        score -= 0.01 if words(album["title"]) == words(simple) else 0.02
    if album.get("record_type") == "single":  # often has the title of the album
        score -= 0.03
    return score


async def _released_in(year: int, albums: list[dict], like: dict) -> list[dict]:
    """The albums with the artist and the title of another one, but of this year.

    Search results are not dated: this takes a request for each of them.
    """
    homonyms = {
        a["id"]: a
        for a in albums
        if a["artist"]["id"] == like["artist"]["id"]
        and words(main_title(a["title"])) == words(main_title(like["title"]))
    }
    details = await asyncio.gather(
        *map(deezer.get_album_data, homonyms), return_exceptions=True
    )
    dated = [
        album
        for album, detail in zip(homonyms.values(), details, strict=True)
        if isinstance(detail, dict)
        and (detail.get("release_date") or "").startswith(str(year))
    ]
    return sorted(dated, key=lambda a: len(a["title"]))  # special editions come last


async def search_deezer_album(
    title: str, artist: str | None, year: int | None = None
) -> list[dict]:
    """Best match for an album, as found in search results.

    Deezer may have it several times, sometimes with a censored version. All those that
    are as good are returned, without the censored ones when there is a choice.

    The year is only used for an album named after its artist, who may have several.
    """

    def score(album: dict) -> float:
        return _album_score(album, title, artist)

    simple = _simple_title(title)
    queries = [
        f"{artist} {title}" if artist else title,
        f"{main_title(artist)} {simple}" if artist else simple,
        simple,  # at least, there will be something to suggest
    ]
    albums: list[dict] = []
    for query in dict.fromkeys(queries):
        albums += (await deezer.search_data(query, "album", CANDIDATES))["data"]
        if found := _best(albums, score):
            if year and artist and words(artist) == words(title):
                albums = await _released_in(year, albums, found) or albums
                found = _best(albums, score) or found
            same = {
                a["id"]: a
                for a in albums
                if score(a) == score(found)
                and a["artist"]["id"] == found["artist"]["id"]
                and words(a["title"]) == words(found["title"])
            }
            explicit = [a for a in same.values() if a.get("explicit_lyrics")]
            return explicit or list(same.values())
    raise NotFoundError("No matching Deezer album", _suggest(albums, title, artist))


async def _find_deezer_album(title: str, artist: str | None) -> dict:
    found, *_ = await search_deezer_album(title, artist)
    return await deezer.get_album_data(found["id"])


async def _find_release_group(
    title: str | None, artist: str | None, upc: str | None
) -> musicbrainz.MusicBrainzReleaseGroup:
    """Find an album by barcode, else by name, all editions together."""
    queries = []
    if upc:
        queries.append((f"barcode:{upc.lstrip('0')} OR barcode:{upc}", True))
    if title and artist:
        queries.append((f"release:{_quote(title)} AND artist:{_quote(artist)}", False))
    for query, exact in queries:
        result = await musicbrainz.search_releases(query, CANDIDATES)
        releases = [r for r in result.releases or [] if r.release_group]
        if exact:
            found = releases[0] if releases else None
        else:
            found = _best(
                releases,
                lambda r: track_score(
                    title or "", artist, r.title, credit_name(r.artist_credit)
                ),
            )
        if found:
            return await musicbrainz.get_release_group(found.release_group.id)
    raise NotFoundError("No matching MusicBrainz album")


async def lookup_album(
    title: str | None = None,
    artist: str | None = None,
    upc: str | None = None,
    lang: str = "en",
) -> dict:
    """Merge everything known about an album.

    Args:
        title: Album title; required without a UPC.
        artist: Artist name, strongly advised with a title.
        upc: UPC/EAN barcode, the most reliable way to identify an album.
        lang: Language of the Wikipedia summary.
    """
    if not upc and not title:
        raise ValueError("Provide a title (ideally with an artist) or a UPC barcode")
    if upc and not (upc := upc.replace(" ", "")).isdecimal():
        raise ValueError(f"Invalid UPC/EAN barcode (digits are expected): {upc!r}")

    sources = _Sources()
    album = await sources.run(
        "deezer",
        deezer.get_album_by_upc(upc)
        if upc
        else _find_deezer_album(title or "", artist),
    )
    if album:
        title = album.get("title") or title
        artist = (album.get("artist") or {}).get("name") or artist
        upc = album.get("upc") or upc
    group = await sources.run("musicbrainz", _find_release_group(title, artist, upc))
    if not album and group is None:
        raise sources.not_found("Album")

    album = album or {}
    summary = None
    if group:
        summary = await sources.run(
            "wikipedia", wikipedia.get_summary_from_links(group.links, lang)
        )
    mb = group.model_dump() if group else {}
    tracks = (album.get("tracks") or {}).get("data") or []

    return prune(
        {
            "title": title or mb.get("title"),
            "artist": artist or credit_name(mb.get("artist_credit")),
            "type": mb.get("primary_type") or album.get("record_type"),
            "secondary_types": mb.get("secondary_types"),
            "release_date": album.get("release_date"),
            "first_release_date": mb.get("first_release_date"),
            "label": album.get("label"),
            "upc": upc,
            "genres": mb.get("genres")
            or _names((album.get("genres") or {}).get("data")),
            "duration_seconds": album.get("duration"),
            "track_count": album.get("nb_tracks"),
            "tracks": [
                {
                    "title": t.get("title"),
                    "duration_seconds": t.get("duration"),
                    "deezer_id": t.get("id"),
                }
                for t in tracks
            ],
            "deezer_fans": album.get("fans"),
            "cover_url": album.get("cover_xl")
            or (
                coverart.front_cover_url(mb["id"], 1200, "release-group")
                if mb
                else None
            ),
            "wikipedia": summary.model_dump() if summary else None,
            "links": mb.get("links"),
            "ids": {
                "deezer_album": album.get("id"),
                "deezer_artist": (album.get("artist") or {}).get("id"),
                "musicbrainz_release_group": mb.get("id"),
                "musicbrainz_artists": [
                    c["mbid"] for c in mb.get("artist_credit") or []
                ],
            },
            "deezer_url": album.get("link"),
            "sources": sources.status,
        }
    )


# --- Artists ---


def _fans(artist: dict) -> int:
    return artist.get("nb_fan") or 0


def _sort_homonyms(artists: list[dict], name: str) -> list[dict]:
    """Artists with this name, the most likely first.

    Among equally good names, it is the most followed. But someone who writes "LiSA"
    wants the Japanese singer, unlike with "Lisa" or "LISA".
    """
    closeness = {a["id"]: round(name_similarity(name, a["name"]), 2) for a in artists}
    named = [a for a in artists if closeness[a["id"]] >= 0.8]
    most = max(map(_fans, named), default=0)

    def likelihood(artist: dict) -> tuple:
        is_meant = (
            has_unusual_capitals(name)
            and artist["name"] == name
            and _fans(artist) * NOTABLE_FANS >= most
        )
        return closeness[artist["id"]], is_meant, _fans(artist)

    return sorted(named, key=likelihood, reverse=True)


async def _homonyms_on_deezer(artist: dict) -> list[dict]:
    """Other artists with the same name, except the obscure ones."""
    name = artist["name"]
    try:
        found = (await deezer.search_data(name, "artist", CANDIDATES))["data"]
    except GrooveError:
        return []  # this is only a warning
    return [
        {"name": a["name"], "deezer_id": a["id"], "deezer_fans": _fans(a)}
        for a in _sort_homonyms(found, name)
        if a["id"] != artist["id"]
        and similarity(a["name"], name) == 1
        and _fans(a) * NOTABLE_FANS >= _fans(artist)
    ]


async def _homonyms_on_musicbrainz(name: str, mbid: str | None) -> list[dict]:
    try:
        with time_limit(HOMONYM_SECONDS):
            found = await _search_mb_artists(name)
    except GrooveError:
        return []
    return [
        {
            "name": a.name,
            "disambiguation": a.disambiguation,
            "country": a.country,
            "mbid": a.id,
        }
        for a in found
        if a.id != mbid and _has_name(a, name)
    ]


async def find_deezer_artist(name: str, *, or_band: bool = False) -> dict:
    """The artist with this name on Deezer.

    With `or_band`, it may be the band of this artist, when most of the songs are there.
    """
    data = await deezer.search_data(name, "artist", CANDIDATES)
    found = next(iter(_sort_homonyms(data["data"], name)), None)
    if or_band:
        bands = (a for a in data["data"] if is_led_by(name, a["name"]))
        band = max(bands, key=_fans, default=None)
        if band and (not found or _fans(band) > BAND_FANS * _fans(found)):
            found = band
    if found is None:
        names = [a["name"] for a in data["data"]]
        raise NotFoundError(
            f"No Deezer artist named {name!r}", [n for n in names if resembles(name, n)]
        )
    return found


async def find_page(
    name: str, *, or_band: bool = False
) -> tuple[dict | None, str | None]:
    """The page of an artist on Deezer, and its MBID when a precision chose it.

    "Jupiter (visual kei)" is the Jupiter that MusicBrainz describes with these words.
    It may have no page, unlike "Olly Alexander (Years & Years)", which is a name.
    """
    plain, precision = split_precision(name)
    if not precision:
        return await find_deezer_artist(name, or_band=or_band), None
    named = [
        a
        for a in (await deezer.search_data(name, "artist", CANDIDATES))["data"]
        if name_similarity(plain, a["name"]) >= 0.8
        and name_similarity(precision, a["name"]) >= 0.8
    ]
    if named:
        return max(named, key=_fans), None

    found = (await deezer.search_data(plain, "artist", CANDIDATES))["data"]
    pages = [
        a for a in _sort_homonyms(found, plain) if similarity(a["name"], plain) == 1
    ]
    for page in pages:
        if precision == str(page["id"]):  # as listed with the homonyms
            return page, None
    homonyms = [a for a in await _search_mb_artists(plain, 100) if _has_name(a, plain)]
    chosen = [a for a in homonyms if _is_described(a, precision)]
    if not chosen:
        notable = [a for a in pages if _fans(a) * NOTABLE_FANS >= _fans(pages[0])]
        if len(homonyms) < 2 and len(notable) < 2:  # no one to mistake it for
            return await find_deezer_artist(plain, or_band=or_band), None
        raise NotFoundError(
            f"No {plain!r} is described as {precision!r}",
            [f"{plain} ({a.disambiguation})" for a in homonyms if a.disambiguation],
        )
    for homonym in chosen[:MAX_CHECKED]:
        artist = await musicbrainz.get_artist(homonym.id)
        if page := await _find_page_of(artist, plain, pages):
            return page, artist.id
    return None, chosen[0].id


def _is_described(artist: musicbrainz.MusicBrainzArtist, precision: str) -> bool:
    return is_described(
        precision,
        [
            artist.disambiguation,
            artist.country,
            artist.area,
            artist.begin_area,
            artist.name,
            *(artist.aliases or []),
            *(artist.genres or []),
        ],
    )


async def _find_page_of(
    artist: musicbrainz.MusicBrainzArtist, name: str, pages: list[dict]
) -> dict | None:
    """The page on Deezer of an artist of MusicBrainz.

    It is linked, or else one of these `pages` with the same name and the same album.
    """
    linked, pages = _deezer_ids(artist), pages[:MAX_CHECKED]
    owners = await musicbrainz.get_artists_on_deezer(
        dict.fromkeys((*linked, *(p["id"] for p in pages)))
    )
    # A page that homonyms share has the songs of the most famous one.
    own = [
        i
        for i in linked
        if not (mbids := owners.get(i))
        or await musicbrainz.choose_artist(mbids) == artist.id
    ]
    if own:
        found = await asyncio.gather(*(deezer.get_artist_data(i) for i in own))
        return max(found, key=_fans)
    for page in pages:
        is_free = page["id"] not in linked and not owners.get(page["id"])
        if is_free and await _have_common_album(page["id"], artist.id, name):
            return page
    return None


def _deezer_ids(artist: musicbrainz.MusicBrainzArtist) -> list[int]:
    """Pages of Deezer that MusicBrainz links to an artist."""
    links = [url for urls in (artist.links or {}).values() for url in urls]
    ids = [
        url.removeprefix(musicbrainz.DEEZER_PAGE)
        for url in links
        if url.startswith(musicbrainz.DEEZER_PAGE)
    ]
    return [int(i) for i in dict.fromkeys(ids) if i.isdecimal()]


async def _search_mb_artists(
    name: str, limit: int = CANDIDATES
) -> list[musicbrainz.MusicBrainzArtist]:
    result = await musicbrainz.search_artists(
        f"artist:{_quote(name)} OR alias:{_quote(name)}", limit
    )
    return result.artists or []


def _has_name(artist: musicbrainz.MusicBrainzArtist, name: str) -> bool:
    return any(similarity(name, n) == 1 for n in (artist.name, *(artist.aliases or [])))


async def _have_common_album(deezer_id: int, mbid: str, name: str) -> bool:
    """Whether an artist on Deezer and one on MusicBrainz made the same album."""
    on_deezer, on_mb = await asyncio.gather(
        deezer.get_artist_albums_data(deezer_id, 100),
        musicbrainz.get_artist_release_groups(mbid, "album"),
    )
    # Homonyms may both have an album with their name, or a "Best Of".
    usual = {song_key(t) for t in (name, "Best Of", "Greatest Hits", "Live")}
    theirs = {song_key(g.title) for g in on_mb["release_groups"] if g.title}
    return bool({song_key(a["title"]) for a in on_deezer["data"]} & theirs - usual)


async def _find_mb_artist(
    name: str,
    deezer_id: int | None = None,
    mbids: list[str] | None = None,
    has_homonyms: bool = False,
) -> musicbrainz.MusicBrainzArtist:
    """An artist on MusicBrainz, who must be the same as the one on Deezer.

    MusicBrainz often knows whose page it is on Deezer (`mbids`). Otherwise, it is the
    first artist with this name, unless it has another page. When there are homonyms, it
    also has to have this page, or an album in common: no data is better than that of
    someone else.
    """
    if mbids:
        return await musicbrainz.get_artist(await musicbrainz.choose_artist(mbids))
    # Results are sorted by relevance; an alias may legitimately differ a lot.
    candidates = await _search_mb_artists(name)
    named = [
        a
        for a in candidates
        if max(similarity(name, n) for n in (a.name, *(a.aliases or []))) >= 0.8
    ]
    exact = [a for a in named if _has_name(a, name)]
    in_doubt = has_homonyms or len(exact) > 1
    for candidate in (exact or named)[:MAX_CHECKED]:
        artist = await musicbrainz.get_artist(candidate.id)
        if deezer_id:
            pages = _deezer_ids(artist)
            # MusicBrainz may not have answered when it was asked whose page it is.
            if deezer_id in pages:
                return artist
            if pages:
                continue
            if in_doubt and not await _have_common_album(deezer_id, artist.id, name):
                continue
        return artist
    if named:
        raise NotFoundError(f"MusicBrainz seems to only know homonyms of {name!r}")
    names = [n for a in candidates for n in (a.name, *(a.aliases or []))]
    raise NotFoundError(
        f"No MusicBrainz artist named {name!r}",
        [n for n in names if resembles(name, n)],
    )


async def _find_lb_artist(
    page: dict, mbids: list[str] | None, limit: int
) -> listenbrainz.ListenBrainzArtist:
    """The artist of a Deezer page on ListenBrainz, when MusicBrainz does not answer.

    Unless its MBID is known, it is found by one of its songs. A link to the page proves
    who it is, and a link to another page that it is someone else. Without any, it must
    have the same name and the same song.
    """
    name = page["name"]
    with time_limit(STAND_IN_SECONDS):
        if mbids and len(mbids) == 1:
            return await listenbrainz.get_artist(mbids[0])
        top = await deezer.get_artist_top_data(page["id"], limit)
        titles = dict.fromkeys(without_version(t["title"]) for t in top["data"])
        for title in list(titles)[:STAND_IN_SONGS]:
            song, found = await listenbrainz.find_song(name, title)
            is_same_song = similarity(title, song) >= 0.8
            for mbid in found:
                if mbids and mbid not in mbids:
                    continue
                artist = await listenbrainz.get_artist(mbid)
                pages = _deezer_ids(artist)
                is_alike = is_same_song and name_similarity(name, artist.name) >= 0.8
                if page["id"] in pages or (is_alike and not pages):
                    return artist
    raise NotFoundError(f"No ListenBrainz artist is surely this {name!r}")


def _studio_albums_on_deezer(albums: list[dict]) -> tuple[list[dict], list[dict]]:
    """Albums and EPs of a page, without the reissues and the live ones that say so."""
    found: dict[str, dict[str, dict]] = {"album": {}, "ep": {}}
    # The shortest title of the first release is that of the original edition.
    for album in sorted(
        albums, key=lambda a: (a.get("release_date") or "9999", len(a["title"]))
    ):
        title, kind = album["title"], album.get("record_type")
        if kind in found and version_rank(title) < 2 and not _NOT_STUDIO.search(title):
            found[kind].setdefault(
                song_key(_simple_title(title)),
                {
                    "title": title,
                    "date": album.get("release_date"),
                    "deezer_id": album["id"],
                },
            )
    return list(found["album"].values()), list(found["ep"].values())


async def _find_albums(
    sources: _Sources,
    artist: musicbrainz.MusicBrainzArtist | None,
    deezer_id: int | None,
) -> tuple[list[dict], list[dict]]:
    """Studio albums and EPs of an artist, from the first catalog that lists any."""
    groups: list[musicbrainz.MusicBrainzReleaseGroup] = []
    if isinstance(artist, listenbrainz.ListenBrainzArtist):
        groups = artist.release_groups
    elif artist:
        found = await sources.run(
            "musicbrainz_albums",
            musicbrainz.get_artist_release_groups(artist.id, "album|ep", 100),
        )
        groups = found["release_groups"] if found else []
        if sources.failed("musicbrainz_albums") and settings.listenbrainz_token:
            with time_limit(STAND_IN_SECONDS):
                other = await sources.run(
                    "listenbrainz_artist", listenbrainz.get_artist(artist.id)
                )
            groups = other.release_groups if other else []
    if groups:
        albums, eps = (
            [
                {"title": g.title, "date": g.first_release_date, "mbid": g.id}
                for g in groups
                if (g.primary_type or "").lower() == kind and not g.secondary_types
            ]
            for kind in ("album", "ep")
        )
        return albums, eps
    if deezer_id is None:
        return [], []
    page = await sources.run(
        "deezer_albums", deezer.get_artist_albums_data(deezer_id, 100)
    )
    return _studio_albums_on_deezer((page or {}).get("data", []))


async def _find_genius_artist(
    names: list[str], songs: list[str], has_homonyms: bool
) -> genius.GeniusArtist:
    """An artist on Genius, who made one of these songs unless nobody has its name."""
    if songs:
        try:
            return await genius.find_artist(names, songs[0])
        except NotFoundError:
            if has_homonyms:
                raise
    return await genius.find_artist(names)


async def lookup_artist(name: str, lang: str = "en", limit: int = 10) -> dict:
    """Merge everything known about an artist.

    MusicBrainz is often saturated. ListenBrainz, which has a copy of its data, takes
    over at the first failure, with a token. When it cannot, MusicBrainz gets a second
    chance, as nothing else has the genres and the way to the biography.

    Args:
        name: Artist or band name, with a precision in brackets for a homonym.
        lang: Language of the Wikipedia biography.
        limit: Maximum number of top tracks and similar artists.
    """
    with give_up_after("musicbrainz", 2):
        return await _merge_artist(name, lang, max(1, min(limit, 50)))


async def _merge_artist(name: str, lang: str, limit: int) -> dict:
    sources = _Sources()
    plain, precision = split_precision(name)
    chosen = None
    if precision:  # if it fails, the name alone would give someone else
        dz, chosen = await find_page(name)
        sources.status["deezer"] = "ok" if dz else "not found: no page of its own"
    else:
        dz = await sources.run("deezer", find_deezer_artist(name))
    # Not at the same time: the name alone may be that of someone else.
    homonyms = await _homonyms_on_deezer(dz) if dz else []
    deezer_ids = [dz["id"], *(h["deezer_id"] for h in homonyms)] if dz else []
    pages = await musicbrainz.get_artists_on_deezer(deezer_ids)
    mbids = [chosen] if chosen else pages.get(dz["id"]) if dz else None

    async def find_on_listenbrainz() -> listenbrainz.ListenBrainzArtist | None:
        if dz is None or not settings.listenbrainz_token:
            return None
        found = await sources.run(
            "listenbrainz_artist", _find_lb_artist(dz, mbids, limit)
        )
        if found:
            give_up("musicbrainz")
        return found

    mb_artist: musicbrainz.MusicBrainzArtist | None = None
    is_silent = dz is not None and dz["id"] not in pages
    if is_silent:
        sources.status["musicbrainz"] = "error: MusicBrainz is not answering"
        mb_artist = await find_on_listenbrainz()
    if mb_artist is None:
        mb_artist = await sources.run(
            "musicbrainz",
            _find_mb_artist(
                dz["name"] if dz else plain,
                dz["id"] if dz else None,
                mbids,
                bool(homonyms),
            ),
        )
        if sources.failed("musicbrainz") and not is_silent:
            mb_artist = await find_on_listenbrainz()
    if dz is None and mb_artist is None:
        raise sources.not_found("Artist")

    async def skipped() -> None:
        return None

    mbid = mb_artist.id if mb_artist else None
    top, (albums, eps), bio, similar, others = await asyncio.gather(
        sources.run("deezer_top", deezer.get_artist_top_data(dz["id"], limit))
        if dz
        else skipped(),
        _find_albums(sources, mb_artist, dz["id"] if dz else None),
        sources.run(
            "wikipedia", wikipedia.get_summary_from_links(mb_artist.links, lang)
        )
        if mb_artist
        else skipped(),
        sources.run("listenbrainz", listenbrainz.get_similar_artists(mbid, limit))
        if mbid
        else skipped(),
        _homonyms_on_musicbrainz(dz["name"] if dz else plain, mbid),
    )
    described = {a["mbid"]: a for a in others}
    homonyms = [
        next(
            (described.pop(m) for m in pages.get(h["deezer_id"], []) if m in described),
            {},
        )
        | h
        for h in homonyms
    ]
    homonyms += described.values()
    dz = dz or {}
    mb = mb_artist.model_dump() if mb_artist else {}
    names = [dz.get("name"), mb.get("name"), *(mb.get("aliases") or [])]
    songs = [without_version(t["title"]) for t in (top or {}).get("data", [])]
    # Little-known artists: other sources fill the gaps of the usual ones.
    related, profile = await asyncio.gather(
        sources.run("deezer_related", deezer.get_artist_related(dz["id"], limit))
        if dz and not similar
        else skipped(),
        sources.run(
            "genius",
            _find_genius_artist([n for n in names if n], songs, bool(homonyms)),
        )
        if settings.genius_access_token and not bio
        else skipped(),
    )
    description = (profile.description if profile else None) or ""
    if len(description) > MAX_BIOGRAPHY:
        description = description[:MAX_BIOGRAPHY] + "…"

    return prune(
        {
            "name": mb.get("name") or dz.get("name"),
            "type": mb.get("type"),
            "disambiguation": mb.get("disambiguation"),
            "country": mb.get("country"),
            "area": mb.get("area"),
            "begin_area": mb.get("begin_area"),
            "life_span": mb.get("life_span"),
            "aliases": (mb.get("aliases") or [])[:10],
            "homonyms": homonyms[:MAX_HOMONYMS],
            "genres": mb.get("genres"),
            "wikipedia": bio.model_dump() if bio else None,
            "genius": {"description": description, "url": profile.url}
            if profile and description
            else None,
            "deezer_fans": dz.get("nb_fan"),
            "picture_url": dz.get("picture_xl"),
            "studio_albums": albums,
            "eps": eps,
            "top_tracks": [
                {
                    "title": t.get("title"),
                    "album": (t.get("album") or {}).get("title"),
                    "deezer_id": t.get("id"),
                }
                for t in (top or {}).get("data", [])
            ],
            "similar_artists": [
                {"name": a.name, "mbid": a.artist_mbid} for a in similar or []
            ]
            or [
                {"name": a["name"], "deezer_id": a["id"]}
                for a in (related or {}).get("data", [])
            ],
            "links": mb.get("links"),
            "ids": {"deezer_artist": dz.get("id"), "musicbrainz_artist": mbid},
            "deezer_url": dz.get("link"),
            "sources": sources.status,
        }
    )
