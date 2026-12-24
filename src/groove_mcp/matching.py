"""Fuzzy comparison of titles and names coming from different catalogs."""

import re
import unicodedata
from difflib import SequenceMatcher

_FEATURING = re.compile(r"\b(?:feat|ft|featuring)\b.*", re.IGNORECASE)
_BRACKETS = re.compile(r"[(\[].*?[)\]]")
_NOT_WORD = re.compile(r"[^\w]+")

# Words marking an alternate version; ignored by the title comparison itself.
_VERSION = re.compile(
    r"\b(?:remix|mix|live|edit|karaoke|instrumental|acoustic|cover|demo|tribute|"
    r"sped up|slowed|version)\b",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    """Lowercase, without accents, punctuation, brackets or featured artists."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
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


def name_similarity(asked: str | None, found: str | None) -> float:
    """Similarity of artist names, knowing that some have a second one.

    For example "Olly Alexander (Years & Years)" or "愛探眼影 (Aisagasu Eye Shadow)".
    """
    names = [found, *re.findall(r"[(\[](.+?)[)\]]", found or "")]
    return max(similarity(asked, name) for name in names)


def resembles(asked: str, found: str) -> bool:
    """Whether a name that does not match is still worth suggesting."""
    a, b = f" {normalize(asked)} ", f" {normalize(found)} "
    if a.isspace() or b.isspace():
        return False
    return a in b or b in a or similarity(asked, found) >= 0.6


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
