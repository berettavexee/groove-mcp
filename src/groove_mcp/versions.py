"""Which version of a song an entry of a catalog is, judging by its title.

Catalogs have dozens of versions of the same hit: "Song", "Song (Radio Edit)", "Song
(DJ Someone Club Mix)"... People who name a song want the one they know.
"""

import re

from .matching import words

LONG_SECONDS = 300  # beyond, there is often a shorter version made for the radio
SHORT_BONUS = 1.1  # which is preferred when it is almost as popular

# What is between brackets, or after a dash.
_PART = re.compile(r"\s*[(\[]([^()\[\]]*)[)\]]|\s+[-–—]\s+([^()\[\]]+)")
_ORIGIN = frozenset({"feat", "ft", "featuring", "with", "from"})
_SOUNDTRACK = frozenset({"soundtrack", "ost"})

_RADIO = frozenset({"radio", "single", "short", "small", "7", "inch", "video"})
_EXTENDED = frozenset({"extended", "club", "12", "long", "maxi"})
_REMIX = frozenset({"remix", "remixes", "rmx", "rework", "bootleg", "mashup", "dub"})
_OTHER_RECORDING = frozenset(
    """live karaoke instrumental acoustic cover demo tribute sped slowed nightcore
    rerecorded recorded unplugged cappella acapella orchestral commentary""".split()
)
# Words that say something of a version, but not that someone else made it.
_PLAIN = frozenset(
    """version ver full mix edit original album lp main vocal mono stereo explicit clean
    remaster remastered digital re the""".split()
)
_MARKERS = (
    _RADIO | _EXTENDED | _REMIX | _OTHER_RECORDING | _PLAIN - {"re", "the", "vocal"}
)
_YEAR = re.compile(r"(?:19|20)\d\d")
_DERIVED_ALBUM = re.compile(
    r"\b(?:remix(?:es|ed)?|mixes|rework\w*|re-?recorded|karaoke|tribute|covers|"
    r"sped up)\b",
    re.I,
)


def _parts(title: str) -> list[tuple[re.Match, list[str]]]:
    """Parts of a title that name a version, rather than a subtitle or a guest."""
    found = []
    for match in _PART.finditer(title):
        part = words(match[1] or match[2] or "")
        if not part or part[0] in _ORIGIN or _SOUNDTRACK.intersection(part):
            continue
        if _MARKERS.intersection(part):
            found.append((match, part))
    return found


def has_version(title: str) -> bool:
    return bool(_parts(title))


def without_version(title: str) -> str:
    """Title without its version, but with its subtitle."""
    original = title
    for match, _ in reversed(_parts(title)):
        title = title[: match.start()] + title[match.end() :]
    return title.strip() or original


def _version_words(title: str) -> set[str]:
    return {word for _, part in _parts(title) for word in part}


def version_rank(title: str, album: str = "") -> int:
    """How far a version is from the original.

    0: the original, or its radio edit, 1: extended, 2: remix, 3: another recording.
    """
    names = _version_words(title)
    by_someone = any(
        w not in _MARKERS | _PLAIN and not _YEAR.fullmatch(w) for w in names
    )
    if names & _OTHER_RECORDING:
        return 3
    if names & _REMIX or by_someone or _DERIVED_ALBUM.search(album):
        return 2
    return 1 if names & _EXTENDED else 0


def is_unofficial_edit(title: str) -> bool:
    """Whether it was shortened by someone else than the radios or the label."""
    names = _version_words(title)
    return "edit" in names and "radio" not in names and version_rank(title) == 2


def _distance(asked: str, title: str, album: str) -> float:
    """How far a version is from the one asked for: below 1, it is this one."""
    wanted, found = _version_words(asked), _version_words(title)
    common = len(wanted & found) / len(wanted | found)
    if wanted <= found or common >= 0.5:
        return 1 - common
    rank = version_rank(title, album)
    if common:  # "Live in Paris" and "Live in Rome"
        return 1 + abs(rank - version_rank(asked))
    return 1.5 + rank  # it is not on Deezer: the usual version is a safer choice


def preference(track: dict, asked: str = "") -> tuple[float, float]:
    """Sorts the versions of a song on Deezer, starting with the one people know.

    It is the closest to the version asked for, if any, or else to the original. Then
    popularity decides, for example between the album and the single.
    """
    title, album = track["title"], (track.get("album") or {}).get("title") or ""
    if has_version(asked):
        distance = _distance(asked, title, album)
    else:
        distance = version_rank(title, album)
    popularity = track.get("rank") or 0
    if not is_long(track):
        popularity *= SHORT_BONUS
    return distance, -popularity


def is_long(track: dict) -> bool:
    return (track.get("duration") or 0) > LONG_SECONDS
