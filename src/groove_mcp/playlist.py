"""Playlists, assembled here so that only the result reaches the conversation.

Choosing tracks takes dozens of requests and hundreds of candidates, none of which
the assistant needs to see: it only decides on the artists.
"""

import asyncio
import csv
import re
from collections import Counter
from pathlib import Path

from . import deezer
from .config import music_dir, settings
from .errors import GrooveError, NotFoundError
from .matching import normalize
from .music import find_deezer_artist
from .output import prune

CANDIDATES = 50  # top tracks considered per artist
MIN_SECONDS, MAX_SECONDS = 60, 600  # neither interludes nor whole concerts

_ALTERNATE = (
    r"\b(?:live|remix(?:ed)?|karaoke|instrumental|acoustic|demo|a cappella|"
    r"sped up|slowed|nightcore|commentary)\b"
)
# "Song (Live)" or "Song - Remix", but not "Live Forever".
_ALTERNATE_TITLE = re.compile(rf"(?:[(\[]|\s[-–—]\s)[^)\]]*{_ALTERNATE}", re.I)
_LIVE_ALBUM = re.compile(r"\blive (?:at|in|from|on)\b|\bunplugged\b", re.I)


def _clock(seconds: int) -> str:
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return (
        f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
    )


def _playable(tracks: list[dict], artist_id: int) -> list[dict]:
    """The artist's own studio tracks, each once, in the given order."""
    kept: dict[str, dict] = {}
    for track in tracks:
        album = (track.get("album") or {}).get("title") or ""
        if (
            track["artist"]["id"] == artist_id  # not a guest on someone else's song
            and track.get("readable") is not False
            and MIN_SECONDS <= track["duration"] <= MAX_SECONDS
            and not _ALTERNATE_TITLE.search(track["title"])
            and not _ALTERNATE_TITLE.search(album)
            and not _LIVE_ALBUM.search(album)
        ):
            kept.setdefault(normalize(track["title"]), track)
    return list(kept.values())


def _arrange(pools: list[tuple[int, list[dict]]], target: int) -> list[dict]:
    """Alternate artists, in proportion to their weight, up to the target duration.

    Each artist has its own pace (its weight) and its own starting point, which
    spreads its tracks evenly over the whole playlist.
    """
    counts = [0] * len(pools)
    chosen: list[dict] = []
    total, previous = 0, None

    def turn(i: int) -> float:
        return (counts[i] + (i + 0.5) / len(pools)) / pools[i][0]

    while ready := [i for i, (_, pool) in enumerate(pools) if counts[i] < len(pool)]:
        i = min([i for i in ready if i != previous] or ready, key=turn)
        track = pools[i][1][counts[i]]
        if chosen and total + track["duration"] / 2 >= target:
            break  # one more track would lead further from the target
        chosen.append(track)
        total += track["duration"]
        counts[i] += 1
        previous = i
    return chosen


async def _related(artist_ids: list[int], excluded: set[str], count: int) -> list[dict]:
    """Similar artists, first those close to several of the given ones."""
    if not count:
        return []
    answers = await asyncio.gather(
        *(deezer.get_artist_related(i, CANDIDATES) for i in artist_ids),
        return_exceptions=True,
    )
    scores: Counter[int] = Counter()
    found = {}
    for artists in _successes(answers):
        for rank, artist in enumerate(artists["data"], 1):
            if artist["id"] in artist_ids or normalize(artist["name"]) in excluded:
                continue
            found[artist["id"]] = artist
            scores[artist["id"]] += 1 / rank
    return [found[i] for i, _ in scores.most_common(count)]


def _successes(answers: list) -> list:
    """Results of a gather, without the anticipated failures unless all failed."""
    for answer in answers:
        if isinstance(answer, BaseException) and not isinstance(answer, GrooveError):
            raise answer
    results = [a for a in answers if not isinstance(a, BaseException)]
    if answers and not results:
        raise answers[0]
    return results


async def _isrc(track: dict) -> str:
    try:
        return (await deezer.get_track_data(track["id"])).get("isrc") or ""
    except GrooveError:
        return ""  # the title and the artist are enough for most services


def _save(name: str, tracks: list[dict], isrcs: list[str]) -> Path:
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
        for track, isrc in zip(tracks, isrcs, strict=True):
            writer.writerow(
                [
                    track["title"],
                    track["artist"]["name"],
                    track["album"]["title"],
                    isrc,
                    _clock(track["duration"]),
                    f"https://www.deezer.com/track/{track['id']}",
                ]
            )
    return path


async def build(
    artists: list[str],
    duration_minutes: int = 120,
    similar: int = 10,
    favorites: list[str] | None = None,
    exclude: list[str] | None = None,
    name: str | None = None,
    save: bool = True,
) -> dict:
    """Build a playlist from the most popular tracks of some artists.

    Args:
        artists: Names of the artists to include.
        duration_minutes: Target duration (10-600).
        similar: Number of similar artists to add (0-30).
        favorites: Artists given twice as many tracks; by default, `artists`.
        exclude: Names of the artists to leave out.
        name: Name of the playlist and of its file.
        save: Write a CSV file.
    """
    if not any(a.strip() for a in artists):
        raise ValueError("Provide at least one artist")
    target = max(10, min(duration_minutes, 600)) * 60
    favorites = artists if favorites is None else favorites
    excluded = {normalize(n) for n in exclude or []}
    names = [
        n
        for n in dict.fromkeys(n.strip() for n in (*artists, *favorites))
        if n and normalize(n) not in excluded
    ]

    answers = await asyncio.gather(
        *(find_deezer_artist(n) for n in names), return_exceptions=True
    )
    missing = {
        n: a.suggestions
        for n, a in zip(names, answers, strict=True)
        if isinstance(a, NotFoundError)
    }
    if names and len(missing) == len(names):
        hints = [s for suggestions in missing.values() for s in suggestions]
        raise NotFoundError(f"No Deezer artist named {', '.join(names)}", hints)
    weights: dict[int, int] = {}
    chosen_artists: dict[int, dict] = {}
    wanted = {normalize(n) for n in favorites}
    for n, answer in zip(names, answers, strict=True):
        if isinstance(answer, NotFoundError):
            continue
        if isinstance(answer, BaseException):
            raise answer
        chosen_artists[answer["id"]] = answer
        weight = 2 if normalize(n) in wanted else 1
        weights[answer["id"]] = max(weight, weights.get(answer["id"], 1))
    if not chosen_artists:
        raise ValueError("Every artist is excluded")

    for artist in await _related(
        list(chosen_artists), excluded, max(0, min(similar, 30))
    ):
        chosen_artists[artist["id"]] = artist
        weights[artist["id"]] = 1

    tops = await asyncio.gather(
        *(deezer.get_artist_top_data(i, CANDIDATES) for i in chosen_artists),
        return_exceptions=True,
    )
    _successes(tops)  # raises when nothing can be done
    pools = [
        (weights[i], _playable(top["data"], i))
        for i, top in zip(chosen_artists, tops, strict=True)
        if not isinstance(top, BaseException)
    ]
    pools = [(weight, pool) for weight, pool in pools if pool]
    tracks = _arrange(pools, target)
    if not tracks:
        raise NotFoundError("These artists have no playable track on Deezer")

    name = (name or "").strip() or f"Playlist {names[0]}"
    total = sum(t["duration"] for t in tracks)
    notes = []
    if total < 0.9 * target and len(tracks) == sum(len(pool) for _, pool in pools):
        notes.append("Not enough tracks for this duration: add artists")
    file = None
    if save:
        isrcs = await asyncio.gather(*(_isrc(t) for t in tracks))
        try:
            file = str(_save(name, tracks, isrcs))
        except OSError as exc:
            notes.append(f"The file could not be written: {exc.strerror}")

    return prune(
        {
            "name": name,
            "duration": _clock(total),
            "track_count": len(tracks),
            "file": file,
            "tracks": [
                f"{t['artist']['name']} - {t['title']} ({_clock(t['duration'])})"
                for t in tracks
            ],
            "tracks_per_artist": dict(
                Counter(t["artist"]["name"] for t in tracks).most_common()
            ),
            "not_found": [
                {"name": n, "did_you_mean": suggestions}
                for n, suggestions in missing.items()
            ],
            "notes": notes,
        }
    )
