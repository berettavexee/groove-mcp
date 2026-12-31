"""Fuzzy comparison of titles and names coming from different catalogs."""

import re
import unicodedata
from collections.abc import Iterable
from difflib import SequenceMatcher

Song = tuple[str, str]  # artist, title
SAME_SONG = 0.9  # score above which a candidate is the song, or a version of it
SHORT_NAME = 6  # letters of a name, up to which each of them counts

_FEATURING = re.compile(r"\b(?:feat|ft|featuring)\b.*", re.IGNORECASE)
_BRACKETS = re.compile(r"[(\[].*?[)\]]")
_NOT_WORD = re.compile(r"[^\w]+")
_JOINED = re.compile(r"\s*[,&+]\s*|\s+(?:/|and|et|with|x)\s+", re.IGNORECASE)

# Words marking an alternate version; ignored by the title comparison itself.
_VERSION = re.compile(
    r"\b(?:remix|mix|live|edit|karaoke|instrumental|acoustic|cover|demo|tribute|"
    r"sped up|slowed|version)\b",
    re.IGNORECASE,
)


# Words that people add to the name of a style, or leave out of it.
_LINKING = frozenset(
    "a and d de des du e et for in l la le les of pour si the y".split()
)
_GENERIC = frozenset(
    """best cantece hits mix music musica musik musique musiques muzica playlist
    playlists song songs""".split()
)


# Words that say nothing of an artist, next to "metal" or "Swedish".
_ARTIST = frozenset("artist band group groupe music musician singer".split())


def _fold(text: str) -> str:
    """Lowercase, without accents."""
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


def words(text: str) -> list[str]:
    """All the words of a text, brackets included, without accents or punctuation."""
    return re.findall(r"[^\W_]+", _fold(text))


def normalize(text: str) -> str:
    """Lowercase, without accents, punctuation, brackets or featured artists."""
    text = _fold(text)
    stripped = _FEATURING.sub("", _BRACKETS.sub(" ", text))
    # Keep the original when stripping leaves nothing, e.g. "(What's...)".
    return " ".join(_NOT_WORD.sub(" ", stripped).split()) or " ".join(
        _NOT_WORD.sub(" ", text).split()
    )


def main_title(title: str) -> str:
    """Title to search for, without brackets or featured artists."""
    return " ".join(_FEATURING.sub("", _BRACKETS.sub(" ", title)).split()) or title


def similarity(a: str | None, b: str | None) -> float:
    """Similarity between 0 and 1."""
    if not a or not b:
        return 0.0
    a, b = normalize(a), normalize(b)
    return 1.0 if a == b else SequenceMatcher(None, a, b).ratio()


def is_same_title(asked: str, found: str) -> bool:
    """Whether two titles hardly differ, whatever their spaces."""
    a, b = (normalize(title).replace(" ", "") for title in (asked, found))
    return similarity(a, b) >= SAME_SONG


def name_similarity(asked: str | None, found: str | None) -> float:
    """Similarity of artist names, knowing that some have a second one.

    For example "Olly Alexander (Years & Years)" or "愛探眼影 (Aisagasu Eye Shadow)".
    """
    names = [found, *re.findall(r"[(\[](.+?)[)\]]", found or "")]
    return max(similarity(asked, name) for name in names)


def is_other_name(asked: str, found: str) -> bool:
    """Whether a short name has another letter: "Tena" is not "YENA".

    In a longer name, it is rather a spelling mistake. A sign may stand for a letter, as
    in "P!nk", and one of the names may have more words, as "The Cure".
    """

    def is_written(name: str, other: str) -> bool:
        pattern = "".join(c if c.isalnum() else ".?" for c in _fold(name))
        return bool(re.fullmatch(pattern, "".join(_fold(other).split())))

    def may_be(name: str) -> bool:
        a, b = words(asked), words(name)
        return (
            set(a) <= set(b)
            or set(b) <= set(a)
            or min(len("".join(a)), len("".join(b))) > SHORT_NAME
            or is_written(asked, name)
            or is_written(name, asked)
        )

    # Some artists have a second name in brackets.
    return not any(may_be(name) for name in (found, *split_precision(found)) if name)


def credit_similarity(asked: str | None, found: str | None) -> float:
    """Similarity of artist names, when only one of several may be credited.

    For example "Tom Misch & Yussef Dayes", whose album is by "Tom Misch" on Deezer.
    """
    alone = {normalize(name) for name in _JOINED.split(asked or "") if name}
    by_one = 0.95 if found and normalize(found) in alone else 0.0
    return max(name_similarity(asked, found), by_one)


def has_unusual_capitals(name: str) -> bool:
    """Whether capitals were chosen, as in "LiSA", who is not "LISA"."""
    return name not in {name.lower(), name.upper(), name.title(), name.capitalize()}


def is_led_by(name: str, band: str) -> bool:
    """Whether a band is named after its leader, as "hide with Spread Beaver"."""
    leader = re.escape(" ".join(_fold(name).split()))
    linked = r"\s*(?:[&+]|\b(?:and|with|et|y|und)\b)\s*\w"
    return bool(leader and re.match(leader + linked, _fold(band)))


def resembles(asked: str, found: str) -> bool:
    """Whether a name that does not match is still worth suggesting."""
    a, b = f" {normalize(asked)} ", f" {normalize(found)} "
    if a.isspace() or b.isspace():
        return False
    return a in b or b in a or similarity(asked, found) >= 0.6


def is_latin(text: str) -> bool:
    """Whether all the letters of a text are Latin ones, accents included."""
    return all("LATIN" in unicodedata.name(c, "") for c in text if c.isalpha())


def in_other_alphabet(asked: str, found: str) -> bool:
    """Whether a name may be the transcription of the other: "Kino" and "Кино".

    There is no telling whether it is, but no resemblance is to be expected.
    """
    return is_latin(asked) != is_latin(found)


def _key_words(text: str) -> list[str]:
    found = words(text)
    kept = [w for w in found if w not in _LINKING]
    # Every letter counts in "d&b".
    return kept if any(len(w) > 1 for w in kept) else found


def is_named(name: str, title: str) -> bool:
    """Whether a title has all the words of a name, in any order.

    Spaces do not matter: "Euro Dance" and "Lofi" stand for "eurodance" and "lo-fi".
    """
    wanted, found = _key_words(name), _key_words(title)
    if not wanted:
        return False
    joined = "".join(wanted)
    if set(wanted) <= set(words(title)):
        return True
    if not joined.isascii():  # Japanese, among others, has no spaces
        return joined in "".join(found)
    return any(
        "".join(found[i:j]) == joined
        for i in range(len(found))
        for j in range(i + 1, len(found) + 1)
    )


def split_precision(name: str) -> tuple[str, str]:
    """A name and what follows it in brackets, as in "Jupiter (visual kei)"."""
    match = re.fullmatch(r"\s*(.+?)\s*[(\[](.+)[)\]]\s*", name)
    return (match[1], match[2]) if match else (name, "")


def is_same_artist(name: str, other: str) -> bool:
    """Whether another name stands for this artist, or for all of its homonyms."""
    if split_precision(other)[1]:
        return words(name) == words(other)
    return normalize(name) == normalize(other)


def is_described(precision: str, known: Iterable[str | None]) -> bool:
    """Whether what is known of an artist has all the words of a precision."""
    wanted = _key_words(precision)
    telling = [w for w in wanted if w not in _ARTIST] or wanted
    return is_named(" ".join(telling), " ".join(k for k in known if k))


def simpler_name(name: str) -> str:
    """Name without the words that say little, or nothing if it is already simple."""
    wanted = _key_words(name)
    kept = [w for w in wanted if w not in _GENERIC]
    return " ".join(kept) if len(kept) < len(wanted) else ""


def track_score(
    title: str, artist: str | None, found_title: str, found_artist: str | None
) -> float:
    """Score a candidate, preferring the version that was asked for."""
    score = similarity(title, found_title)
    if artist:
        # The weakest side decides: a right title by someone else is a miss.
        score = min(score, name_similarity(artist, found_artist))
    wanted = {m.casefold() for m in _VERSION.findall(title)}
    found = {m.casefold() for m in _VERSION.findall(found_title)}
    return score - 0.05 * len(wanted ^ found)


def first_year(
    song: Song,
    candidates: Iterable[tuple[str, str | None, int | None]],
    *,
    closest: bool = False,
) -> int | None:
    """Year of a song: the earliest of the candidates (title, artist, year) that fit.

    With `closest`, only the best titles count, even when they have no year. This suits
    catalogs with an entry for each version, rather than for each release.
    """
    artist, title = song
    scored = [
        (score, year)
        for found_title, found_artist, year in candidates
        if (score := track_score(title, artist, found_title, found_artist)) >= SAME_SONG
    ]
    best = max((score for score, _ in scored), default=0) if closest else 0
    return min((year for score, year in scored if year and score >= best), default=None)
