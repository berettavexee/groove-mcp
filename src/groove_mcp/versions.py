"""Which version of a song an entry of a catalog is, judging by its title.

Catalogs have dozens of versions of the same hit: "Song", "Song (Radio Edit)", "Song
(DJ Someone Club Mix)"... People who name a song want the one they know.
"""

import re
import unicodedata

from .matching import normalize, words

LONG_SECONDS = 300  # beyond, there is often a shorter version made for the radio
SHORT_BONUS = 1.1  # which is preferred when it is almost as popular
# A version with the same title, this much shorter and this popular, is the usual one.
TWIN_LENGTH = 0.7
TWIN_POPULARITY = 0.6

# What is between brackets, or after a dash.
_PART = re.compile(
    r"\s*[(\[（【]([^()\[\]（）【】]*)[)\]）】]|\s+[-–—]\s+([^()\[\]（）【】]+)"
)
_BRACKET = re.compile(r"[()\[\]（）【】]")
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
_REMASTER = frozenset({"remaster", "remastered"})
# The minute and a half of a song that opens an anime.
_EXCERPT = re.compile(
    r"\b(?:tv|anime)[ -]?(?:size|edit|ver|version|cut|mix)\b"
    r"|(?:tv|テレビ|アニメ)\s*(?:サイズ|ver|バージョン)",
    re.I,
)
# Made by others: karaoke, music boxes and covers sold under the name of the original.
_IMITATION = re.compile(
    r"原曲歌手|\b(?:originally|as) performed by\b|\bin the style of\b|"
    r"\bmade famous by\b|[(\[【][^)\]】]*(?:カラオケ|オルゴール)",
    re.I,
)
_IMITATION_ALBUM = re.compile(r"カラオケ|オルゴール")
_YEAR = re.compile(r"(?:19|20)\d\d")
CENSORED = 3  # `explicit_content_lyrics` of Deezer: 1 is explicit, 0 is not
_REMAKE = re.compile(r"(?<=\w) (?:(?:19|20)\d\d|2k\d\d)$")
_DERIVED_ALBUM = re.compile(
    r"\b(?:remix(?:es|ed)?|mixes|rework\w*|re-?recorded|karaoke|tribute|covers|"
    r"sped up)\b",
    re.I,
)


def _plain(text: str) -> str:
    """Text with the usual letters and brackets, instead of the full-width ones."""
    return unicodedata.normalize("NFKC", text)


def _parts(title: str) -> list[tuple[re.Match, list[str]]]:
    """Parts of a title that name a version, rather than a subtitle or a guest."""
    found = []
    for match in _PART.finditer(title):
        part = words(match[1] or match[2] or "")
        if not part or part[0] in _ORIGIN or _SOUNDTRACK.intersection(part):
            continue
        if _MARKERS.intersection(part) or _EXCERPT.search(_plain(match[0])):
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


def song_key(title: str) -> str:
    """What the titles of all the versions of a song have in common.

    "Luvstruck 2010" is a new version of "Luvstruck". This only makes sense among the
    songs of an artist: "Disco 2000" is not the "Disco" of someone else. Spaces do not
    matter: "9PM" and "9 PM" are the same song.
    """
    return _REMAKE.sub("", normalize(without_version(title))).replace(" ", "")


def song_keys(title: str) -> tuple[str, str]:
    """Keys of a song without and with its subtitle, if it is in brackets.

    Together, they tell that "9 PM - Till I Come" is "9PM (Till I Come)".
    """
    return song_key(title), song_key(_BRACKET.sub(" ", without_version(title)))


def is_remake(title: str) -> bool:
    """Whether a title ends with a year, like the new versions of old hits."""
    return bool(_REMAKE.search(normalize(without_version(title))))


def _version_words(title: str) -> set[str]:
    return {word for _, part in _parts(title) for word in part}


def is_imitation(title: str, album: str = "") -> bool:
    """Whether it is a karaoke version, or a copy made by someone else."""
    title, album = _plain(title), _plain(album)
    return bool(
        _IMITATION.search(title)
        or _IMITATION.search(album)
        or _IMITATION_ALBUM.search(album)
        or "karaoke" in _version_words(title) | _version_words(album)
    )


def version_rank(title: str, album: str = "") -> int:
    """How far a version is from the original.

    0: the original, or its radio edit, 1: extended, 2: remix, 3: another recording,
    4: an excerpt.
    """
    parts = _parts(title)
    names = {word for _, part in parts for word in part}
    by_someone = any(
        w not in _MARKERS | _PLAIN and not _YEAR.fullmatch(w)
        for _, part in parts
        if not _REMASTER.intersection(part)  # "2015 Paisley Park Remaster"
        for w in part
    )
    if any(_EXCERPT.search(_plain(match[0])) for match, _ in parts):
        return 4
    if names & _OTHER_RECORDING or is_imitation(title, album):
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


def is_censored(track: dict) -> bool:
    """Whether words were removed from it. Its title rarely says so."""
    return track.get("explicit_content_lyrics") == CENSORED


def preference(track: dict, asked: str = "") -> tuple[float, float]:
    """Sorts the versions of a song on Deezer, starting with the one people know.

    It is the closest to the version asked for, if any, or else to the original,
    censored only when there is nothing better than a remix. Then popularity decides,
    for example between the album and the single.
    """
    title, album = track["title"], (track.get("album") or {}).get("title") or ""
    if has_version(asked):
        distance = _distance(asked, title, album)
    else:
        distance = version_rank(title, album)
    if is_censored(track):
        distance += 0.5
    popularity = track.get("rank") or 0
    if not is_long(track):
        popularity *= SHORT_BONUS
    return distance, -popularity


def is_other_version(track: dict, asked: str) -> bool:
    """Whether it is neither the usual version of a song, nor the one asked for."""
    title, album = track["title"], (track.get("album") or {}).get("title") or ""
    if version_rank(title, album) < 2:
        return False
    return not has_version(asked) or _distance(asked, title, album) >= 1


def is_long(track: dict) -> bool:
    return (track.get("duration") or 0) > LONG_SECONDS


def is_shorter_twin(track: dict, long: dict) -> bool:
    """Whether a track shows that a long one is an extended mix that does not say so.

    The short one has the very same title. Otherwise, as with "Purple Rain (7" Single
    Edit)", the long one is the original.
    """
    return (
        is_long(long)
        and (track.get("duration") or 0) <= TWIN_LENGTH * long["duration"]
        and (track.get("rank") or 0) >= TWIN_POPULARITY * (long.get("rank") or 0)
        and track["artist"]["id"] == long["artist"]["id"]
        and words(track["title"]) == words(long["title"])
        and version_rank(track["title"], (track.get("album") or {}).get("title") or "")
        <= version_rank(long["title"], (long.get("album") or {}).get("title") or "")
    )
