"""Wikipedia summaries for artists and albums, found through their MBID.

MusicBrainz links to Wikidata, which links to the article in each language: this
avoids the homonyms a search by name would bring back.
"""

import re
from typing import Any
from urllib.parse import quote

from pydantic import BaseModel

from . import musicbrainz
from .errors import NotFoundError, UpstreamUnavailableError
from .http import ApiClient

_LANG_RE = re.compile(r"[a-z]{2,3}")
_QID_RE = re.compile(r"/(Q[0-9]+)$")

_wikidata = ApiClient("wikipedia", "Wikidata", "https://www.wikidata.org/w/api.php")


class WikipediaSummary(BaseModel):
    title: str
    lang: str
    description: str | None = None
    extract: str | None = None
    url: str | None = None
    image_url: str | None = None


async def get_summary(title: str, lang: str = "en") -> WikipediaSummary:
    """Get the introduction of a Wikipedia article."""
    api = ApiClient(
        "wikipedia", "Wikipedia", f"https://{lang}.wikipedia.org/api/rest_v1"
    )
    # The language is not in the path, and must be part of the cache key.
    data = await api.get(
        f"/page/summary/{quote(title.replace(' ', '_'), safe='')}",
        {"lang": lang},
        not_found=f"No Wikipedia article named {title!r} in {lang!r}",
    )
    return WikipediaSummary(
        title=data["title"],
        lang=lang,
        description=data.get("description"),
        extract=data.get("extract"),
        url=data.get("content_urls", {}).get("desktop", {}).get("page"),
        image_url=((data.get("originalimage") or {}).get("source") or "").split("?")[0]
        or None,
    )


def _check(data: Any) -> None:
    """Wikidata reports its errors with HTTP 200, mostly when it is too busy."""
    if isinstance(data, dict) and (error := data.get("error")):
        raise UpstreamUnavailableError(f"Wikidata error: {error.get('info')}")


async def get_summary_from_links(
    links: dict[str, list[str]] | None, lang: str = "en"
) -> WikipediaSummary:
    """Get the article matching MusicBrainz links, in English as a fallback."""
    if not _LANG_RE.fullmatch(lang):
        raise ValueError(f"lang must be a Wikipedia language code: {lang!r}")
    urls = (links or {}).get("wikidata") or [""]
    match = _QID_RE.search(urls[0])
    if match is None:
        raise NotFoundError("MusicBrainz has no Wikidata link for this item")

    qid = match[1]
    data = await _wikidata.get(
        "",
        {
            "action": "wbgetentities",
            "ids": qid,
            "props": "sitelinks",
            "sitefilter": "|".join(sorted({f"{lang}wiki", "enwiki"})),
            "format": "json",
        },
        check=_check,
    )
    sitelinks = data.get("entities", {}).get(qid, {}).get("sitelinks", {})
    for candidate in dict.fromkeys((lang, "en")):
        if title := sitelinks.get(f"{candidate}wiki", {}).get("title"):
            return await get_summary(title, candidate)
    raise NotFoundError(f"No Wikipedia article in {lang!r} or English for this item")


async def get_artist_summary(artist_mbid: str, lang: str = "en") -> WikipediaSummary:
    artist = await musicbrainz.get_artist(artist_mbid)
    return await get_summary_from_links(artist.links, lang)


async def get_album_summary(
    release_group_mbid: str, lang: str = "en"
) -> WikipediaSummary:
    group = await musicbrainz.get_release_group(release_group_mbid)
    return await get_summary_from_links(group.links, lang)
