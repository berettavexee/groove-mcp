"""MusicBrainz metadata tools for MCP.

MusicBrainz is an open music encyclopedia. No authentication required.
Rate limit: 1 request per second, enforced here for the whole process.
API docs: https://musicbrainz.org/doc/MusicBrainz_API
"""

import re
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from . import __version__
from .cache import cached_items, year_ttl
from .errors import NotFoundError
from .http import ApiClient, time_limit
from .matching import normalize

MUSICBRAINZ_API_BASE = "https://musicbrainz.org/ws/2"
USER_AGENT = f"groove-mcp/{__version__} (https://github.com/berettavexee/groove-mcp)"

_api = ApiClient(
    "musicbrainz",
    "MusicBrainz",
    MUSICBRAINZ_API_BASE,
    min_interval=1.1,
    user_agent=USER_AGENT,
)

_MBID_RE = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_ISRC_RE = re.compile(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}")

ISRCS_PER_SEARCH = 50
ARTISTS_PER_SEARCH = 80
NAMES_PER_SEARCH = 10
PAGES_PER_REQUEST = 50
PAGES_SECONDS = 6.0  # without an answer, names are used instead
DEEZER_PAGE = "https://www.deezer.com/artist/"

RECORDING_INC = (
    "artist-credits",
    "releases",
    "release-groups",
    "isrcs",
    "genres",
    "artist-rels",
    "work-rels",
    "work-level-rels",
)
RELEASE_INC = ("artist-credits", "labels", "recordings", "release-groups", "genres")
ARTIST_INC = ("aliases", "genres", "url-rels")
RELEASE_GROUP_INC = ("artist-credits", "genres", "url-rels")
RELEASE_GROUP_TYPES = frozenset({"album", "single", "ep", "broadcast", "other"})

MAX_RELEASES = 10


def _to_kebab(s: str) -> str:
    """Convert snake_case to kebab-case for MusicBrainz JSON fields."""
    return s.replace("_", "-")


class MusicBrainzBase(BaseModel):
    model_config = ConfigDict(alias_generator=_to_kebab, populate_by_name=True)


class MusicBrainzReleaseGroup(MusicBrainzBase):
    id: str  # MBID
    title: str
    primary_type: str | None = None  # Album, Single, EP...
    secondary_types: list[str] | None = None  # Live, Compilation, Remix...
    first_release_date: str | None = None
    disambiguation: str | None = None

    artist_credit: list[dict] | None = None
    genres: list[str] | None = None
    links: dict[str, list[str]] | None = None


class MusicBrainzRecording(MusicBrainzBase):
    id: str  # MBID
    title: str
    score: int | None = None  # search relevance, 0-100
    length: int | None = None  # milliseconds
    disambiguation: str | None = None
    first_release_date: str | None = None
    isrcs: list[str] | None = None

    artist_credit: list[dict] | None = None
    genres: list[str] | None = None
    credits: list[dict] | None = None  # producers, performers, writers...
    releases: list[dict] | None = None  # one per album, MAX_RELEASES at most
    release_count: int | None = None


class MusicBrainzRelease(MusicBrainzBase):
    id: str  # MBID
    title: str
    score: int | None = None
    date: str | None = None
    country: str | None = None
    status: str | None = None  # Official, Promotion, Bootleg...
    disambiguation: str | None = None
    barcode: str | None = None
    track_count: int | None = None

    artist_credit: list[dict] | None = None
    genres: list[str] | None = None
    label_info: list[dict] | None = None
    release_group: MusicBrainzReleaseGroup | None = None
    media: list[dict] | None = None


class MusicBrainzArtist(MusicBrainzBase):
    id: str  # MBID
    name: str
    score: int | None = None
    sort_name: str | None = None
    disambiguation: str | None = None
    type: str | None = None  # Person, Group, Orchestra...
    gender: str | None = None
    country: str | None = None
    life_span: dict | None = None

    begin_area: str | None = None
    area: str | None = None
    aliases: list[str] | None = None
    genres: list[str] | None = None
    links: dict[str, list[str]] | None = None


class ArtistProfile(BaseModel):
    """What a search tells about an artist, enough to compare it with others."""

    mbid: str
    name: str
    aliases: list[str] = []
    country: str | None = None
    tags: dict[str, int] = {}  # genres, but not only, with their votes

    @field_validator("tags", mode="before")
    @classmethod
    def _without_votes(cls, value: Any) -> Any:
        """Accept the lists of tags that older versions saved in the cache."""
        return dict.fromkeys(value, 1) if isinstance(value, list) else value


class MusicBrainzSearchResult(MusicBrainzBase):
    count: int
    offset: int
    recordings: list[MusicBrainzRecording] | None = None
    releases: list[MusicBrainzRelease] | None = None
    artists: list[MusicBrainzArtist] | None = None


# --- Parsing: MusicBrainz documents are huge, keep what describes the music ---


def check_mbid(mbid: str) -> str:
    """Return the MBID in canonical form, or raise ValueError."""
    mbid = mbid.strip().lower()
    if not _MBID_RE.fullmatch(mbid):
        raise ValueError(f"Invalid MusicBrainz ID (a UUID is expected): {mbid!r}")
    return mbid


def _name(entity: dict | None) -> str | None:
    return (entity or {}).get("name")


def _artist_credit(data: dict) -> list[dict] | None:
    credit = data.get("artist-credit")
    if not credit:
        return None
    return [
        {
            "name": c.get("name"),
            "mbid": (c.get("artist") or {}).get("id"),
            **({"joinphrase": c["joinphrase"]} if c.get("joinphrase") else {}),
        }
        for c in credit
    ]


def credit_name(credit: list[dict] | None) -> str | None:
    """Full artist name, e.g. "Daft Punk feat. Pharrell Williams"."""
    if not credit:
        return None
    return "".join(f"{c['name']}{c.get('joinphrase', '')}" for c in credit)


def _genres(data: dict, limit: int = 8) -> list[str] | None:
    """Most voted genres, falling back to free-form tags."""
    items = data.get("genres") or data.get("tags") or []
    ranked = sorted(items, key=lambda g: -(g.get("count") or 0))
    return [g["name"] for g in ranked[:limit]] or None


def _links(data: dict) -> dict[str, list[str]] | None:
    links: dict[str, list[str]] = {}
    for rel in data.get("relations") or []:
        url = (rel.get("url") or {}).get("resource")
        if url and not rel.get("ended"):
            links.setdefault(rel["type"], []).append(url)
    return links or None


def _credits(data: dict) -> list[dict] | None:
    """People linked to a recording, and to the works it performs."""
    credits: list[dict] = []
    for rel in data.get("relations") or []:
        if rel.get("artist"):
            credit = {
                "role": rel["type"],
                "name": rel["artist"].get("name"),
                "mbid": rel["artist"].get("id"),
            }
            if rel.get("attributes"):  # e.g. the instrument played
                credit["details"] = rel["attributes"]
            if credit not in credits:
                credits.append(credit)
        elif rel.get("work"):
            credits.extend(c for c in _credits(rel["work"]) or [] if c not in credits)
    return credits or None


def _release_group(data: dict | None) -> MusicBrainzReleaseGroup | None:
    if not data:
        return None
    return MusicBrainzReleaseGroup(
        **{
            **data,
            "artist-credit": _artist_credit(data),
            "genres": _genres(data),
            "links": _links(data),
        }
    )


def _release_summary(data: dict) -> dict:
    group = data.get("release-group") or {}
    summary = {
        "id": data["id"],
        "title": data.get("title"),
        "date": data.get("date"),
        "country": data.get("country"),
        "status": data.get("status"),
        "type": group.get("primary-type"),
        "secondary_types": group.get("secondary-types"),
        "release_group_mbid": group.get("id"),
    }
    return {k: v for k, v in summary.items() if v}


def _first_editions(releases: list[dict]) -> list[dict]:
    """Oldest official edition of each album, oldest album first."""
    editions: dict[str, dict] = {}
    for release in sorted(
        releases,
        key=lambda r: (r.get("status") != "Official", r.get("date") or "9999"),
    ):
        group = (release.get("release-group") or {}).get("id") or release["id"]
        editions.setdefault(group, release)
    return list(editions.values())


def _recording(data: dict) -> MusicBrainzRecording:
    all_releases = data.get("releases") or []
    releases = _first_editions(all_releases)
    return MusicBrainzRecording(
        **{
            **data,
            "artist-credit": _artist_credit(data),
            "genres": _genres(data),
            "credits": _credits(data),
            "releases": [_release_summary(r) for r in releases[:MAX_RELEASES]] or None,
            "release_count": len(all_releases) or None,
        }
    )


def _release(data: dict) -> MusicBrainzRelease:
    labels = [
        {"name": _name(i.get("label")), "catalog_number": i.get("catalog-number")}
        for i in data.get("label-info") or []
    ]
    media = [
        {
            "position": m.get("position"),
            "format": m.get("format"),
            "track_count": m.get("track-count"),
            "tracks": [
                {
                    "number": t.get("number"),
                    "title": t.get("title"),
                    "length": t.get("length"),
                    "recording_mbid": (t.get("recording") or {}).get("id"),
                }
                for t in m.get("tracks") or []
            ],
        }
        for m in data.get("media") or []
    ]
    return MusicBrainzRelease(
        **{
            **data,
            "artist-credit": _artist_credit(data),
            "genres": _genres(data),
            "label-info": labels or None,
            "release-group": _release_group(data.get("release-group")),
            "media": media or None,
        }
    )


def _artist(data: dict) -> MusicBrainzArtist:
    aliases = [
        a["name"]
        for a in data.get("aliases") or []
        if a.get("type") != "Search hint"
        and a["name"].casefold() != data["name"].casefold()
    ]
    return MusicBrainzArtist(
        **{
            **data,
            "area": _name(data.get("area")),
            "begin-area": _name(data.get("begin-area")),
            "aliases": list(dict.fromkeys(aliases)) or None,
            "genres": _genres(data),
            "links": _links(data),
        }
    )


# --- Requests ---


async def _get(path: str, params: dict | None = None, not_found: str = "") -> dict:
    return await _api.get(
        path, {"fmt": "json", **(params or {})}, not_found=not_found or None
    )


async def _lookup(entity: str, mbid: str, inc: list[str] | tuple[str, ...]) -> dict:
    mbid = check_mbid(mbid)
    params = {"inc": " ".join(inc)} if inc else {}
    return await _get(f"/{entity}/{mbid}", params, f"No MusicBrainz {entity} {mbid}")


async def _search(entity: str, query: str, limit: int, offset: int) -> dict:
    return await _get(
        f"/{entity}",
        {"query": query, "limit": max(1, min(limit, 100)), "offset": max(0, offset)},
    )


async def search_recordings(
    query: str, limit: int = 25, offset: int = 0
) -> MusicBrainzSearchResult:
    """Search MusicBrainz for recordings (tracks).

    Query syntax: https://musicbrainz.org/doc/Indexed_Search_Syntax
    Examples: 'recording:"One More Time" AND artist:"Daft Punk"',
              'isrc:GBDUW0000053'
    """
    data = await _search("recording", query, limit, offset)
    return MusicBrainzSearchResult(
        count=data["count"],
        offset=data["offset"],
        recordings=[_recording(r) for r in data.get("recordings", [])],
    )


def _years_by_isrc(data: dict) -> dict[str, int]:
    years: dict[str, int] = {}
    for recording in data["recordings"]:
        year = (recording.get("first-release-date") or "")[:4]
        for isrc in recording.get("isrcs") or [] if year.isdecimal() else []:
            years[isrc] = min(int(year), years.get(isrc, 9999))
    return years


async def _fetch_release_years(isrcs: list[str]) -> dict[str, int | None]:
    years: dict[str, int | None] = dict.fromkeys(isrcs)
    for start in range(0, len(isrcs), ISRCS_PER_SEARCH):
        batch = " OR ".join(isrcs[start : start + ISRCS_PER_SEARCH])
        data = await _api.get(
            "/recording",
            {"fmt": "json", "query": f"isrc:({batch})", "limit": 100},
            cache=False,  # megabytes, of which only the years are kept
        )
        # A recording may have other ISRCs than those requested.
        years |= {k: v for k, v in _years_by_isrc(data).items() if k in years}
    return years


async def get_release_years(isrcs: Iterable[str]) -> tuple[dict[str, int | None], bool]:
    """Year of the first release of many tracks, with a request for every 50.

    Returns the years by ISRC (None when unknown), and whether MusicBrainz answered.
    """
    return await cached_items(
        "musicbrainz",
        "/release-year",
        sorted({isrc for isrc in isrcs if _ISRC_RE.fullmatch(isrc)}),
        _fetch_release_years,
        ttl=year_ttl,
    )


async def search_releases(
    query: str, limit: int = 25, offset: int = 0
) -> MusicBrainzSearchResult:
    """Search MusicBrainz for releases (albums)."""
    data = await _search("release", query, limit, offset)
    return MusicBrainzSearchResult(
        count=data["count"],
        offset=data["offset"],
        releases=[_release(r) for r in data.get("releases", [])],
    )


async def search_artists(
    query: str, limit: int = 25, offset: int = 0
) -> MusicBrainzSearchResult:
    """Search MusicBrainz for artists."""
    data = await _search("artist", query, limit, offset)
    return MusicBrainzSearchResult(
        count=data["count"],
        offset=data["offset"],
        artists=[_artist(a) for a in data.get("artists", [])],
    )


def _profile(data: dict) -> dict:
    # Aliases in English come first: other catalogs often use them.
    aliases = sorted(data.get("aliases") or [], key=lambda a: a.get("locale") != "en")
    return {
        "mbid": data["id"],
        "name": data["name"],
        "aliases": [a["name"] for a in aliases],
        "country": data.get("country"),
        "tags": {
            t["name"].casefold(): t["count"]
            for t in data.get("tags") or []
            if (t.get("count") or 0) > 0
        },
    }


async def _search_profiles(query: str) -> list[dict]:
    data = await _api.get(
        "/artist",
        {"fmt": "json", "query": query, "limit": 100},
        cache=False,  # each profile has its own entry
    )
    return [_profile(a) for a in data.get("artists") or []]


def _lacks_votes(profile: dict | None) -> bool:
    return profile is not None and isinstance(profile["tags"], list)


def _profile_ttl(profile: dict | list | None) -> int:
    return (30 if profile else 7) * 86400


async def get_artist_profiles(mbids: Iterable[str]) -> dict[str, ArtistProfile]:
    """Names, country and tags of many artists, with a request for every 80."""

    async def fetch(ids: list[str]) -> dict[str, dict | None]:
        found: dict[str, dict | None] = dict.fromkeys(ids)  # some were merged
        for start in range(0, len(ids), ARTISTS_PER_SEARCH):
            batch = " OR ".join(ids[start : start + ARTISTS_PER_SEARCH])
            found |= {p["mbid"]: p for p in await _search_profiles(f"arid:({batch})")}
        return found

    profiles, _ = await cached_items(
        "musicbrainz", "/artist-profile", mbids, fetch, _profile_ttl, _lacks_votes
    )
    return {k: ArtistProfile(**p) for k, p in profiles.items() if p}


async def get_artists_on_deezer(deezer_ids: Iterable[int]) -> dict[int, list[str]]:
    """MBIDs of the artists who have these pages on Deezer, with a request for every 50.

    This tells homonyms apart, but some of them share a page: there are two Nirvana on
    the same one. The list is empty when MusicBrainz does not know a page, and the page
    is missing when MusicBrainz did not answer.
    """

    async def fetch(ids: list[int]) -> dict[int, list[str]]:
        found: dict[int, list[str]] = {i: [] for i in ids}
        for start in range(0, len(ids), PAGES_PER_REQUEST):
            pages = [
                f"{DEEZER_PAGE}{i}" for i in ids[start : start + PAGES_PER_REQUEST]
            ]
            try:
                data = await _api.get(
                    "/url",
                    {"fmt": "json", "resource": pages, "inc": "artist-rels"},
                    cache=False,  # each page has its own entry
                )
            except NotFoundError:  # none of them
                continue
            for url in data.get("urls", [data]):  # a single page is not in a list
                found[int(url["resource"].removeprefix(DEEZER_PAGE))] = [
                    r["artist"]["id"] for r in url.get("relations", []) if "artist" in r
                ]
        return found

    with time_limit(PAGES_SECONDS):
        mbids, _ = await cached_items(
            "musicbrainz", "/deezer-artist", deezer_ids, fetch, _profile_ttl
        )
    return mbids


async def choose_artist(mbids: list[str]) -> str:
    """The most famous of the artists who share a page."""
    if len(mbids) == 1:
        return mbids[0]
    famous = _most_famous(mbids, await get_artist_profiles(mbids))
    return famous.mbid if famous else mbids[0]


def _most_famous(
    mbids: list[str], profiles: dict[str, ArtistProfile]
) -> ArtistProfile | None:
    """Among those who share a page, the one with the most votes for its genres."""
    known = [profiles[m] for m in mbids if m in profiles]
    return max(known, key=lambda p: sum(p.tags.values()), default=None)


async def find_same_artists(names: dict[int, str]) -> dict[int, ArtistProfile]:
    """The same artists as on Deezer, from their names by Deezer ID.

    The name is only used for those whose page is unknown: it may be that of others.
    """
    pages = await get_artists_on_deezer(names)
    profiles = await get_artist_profiles(m for mbids in pages.values() for m in mbids)
    found = {
        deezer_id: artist
        for deezer_id, mbids in pages.items()
        if (artist := _most_famous(mbids, profiles))
    }
    others = {i: n for i, n in names.items() if i not in found}
    named = await find_artist_profiles(others.values()) if others else {}
    return found | {i: named[n] for i, n in others.items() if n in named}


async def find_artist_profiles(names: Iterable[str]) -> dict[str, ArtistProfile]:
    """The artists with these exact names, with a request for every 10.

    Among homonyms, the one with the most tags is the most famous.
    """

    async def fetch(wanted: list[str]) -> dict[str, dict | None]:
        found: dict[str, dict | None] = dict.fromkeys(wanted)
        for start in range(0, len(wanted), NAMES_PER_SEARCH):
            batch = wanted[start : start + NAMES_PER_SEARCH]
            quoted = ['"' + re.sub(r'[\\"]', " ", n).strip() + '"' for n in batch]
            profiles = await _search_profiles(
                " OR ".join(f"artist:{q} OR alias:{q}" for q in quoted)
            )
            for name in batch:
                homonyms = [
                    p
                    for p in profiles
                    if normalize(name) in map(normalize, (p["name"], *p["aliases"]))
                ]
                if homonyms:
                    found[name] = max(homonyms, key=lambda p: len(p["tags"]))
                elif len(profiles) >= 100:  # it may be further in the results
                    del found[name]
        return found

    profiles, _ = await cached_items(
        "musicbrainz", "/artist-named", names, fetch, _profile_ttl, _lacks_votes
    )
    return {k: ArtistProfile(**p) for k, p in profiles.items() if p}


async def search_artists_by_genre(
    genres: Iterable[str], country: str
) -> list[ArtistProfile]:
    """Artists of a country with at least one of these genres, 100 at most."""
    tags = " OR ".join('"' + g.replace('"', " ") + '"' for g in sorted(genres))
    data = await _search("artist", f"tag:({tags}) AND country:{country}", 100, 0)
    return [ArtistProfile(**_profile(a)) for a in data.get("artists") or []]


# Releases have no rating: users rate the album, which is the release group.
RATING_ENTITIES = frozenset({"recording", "release-group", "artist", "work", "label"})


async def get_ratings(entity: str, mbid: str) -> dict:
    """Community rating of a MusicBrainz entity (inc=ratings needs no auth)."""
    entity = entity.strip().lower()
    if entity not in RATING_ENTITIES:
        raise ValueError(f"entity must be one of: {', '.join(sorted(RATING_ENTITIES))}")
    data = await _lookup(entity, mbid, ("ratings",))
    rating = data.get("rating") or {}
    return {
        "entity": entity,
        "mbid": check_mbid(mbid),
        "rating": rating.get("value"),
        "votes": rating.get("votes-count"),
    }


async def get_recording(
    mbid: str, inc: list[str] | tuple[str, ...] = RECORDING_INC
) -> MusicBrainzRecording:
    """Get a recording by MBID, with ISRCs, releases, genres and credits."""
    return _recording(await _lookup("recording", mbid, inc))


async def get_release(
    mbid: str, inc: list[str] | tuple[str, ...] = RELEASE_INC
) -> MusicBrainzRelease:
    """Get a release by MBID, with labels, release group and tracklist."""
    return _release(await _lookup("release", mbid, inc))


async def get_release_group(
    mbid: str, inc: list[str] | tuple[str, ...] = RELEASE_GROUP_INC
) -> MusicBrainzReleaseGroup:
    """Get a release group (an album, all editions together) by MBID."""
    group = _release_group(await _lookup("release-group", mbid, inc))
    assert group is not None
    return group


async def get_artist(
    mbid: str, inc: list[str] | tuple[str, ...] = ARTIST_INC
) -> MusicBrainzArtist:
    """Get an artist by MBID, with aliases, genres and external links."""
    return _artist(await _lookup("artist", mbid, inc))


async def get_artist_release_groups(
    artist_mbid: str, type_: str | None = "album", limit: int = 50, offset: int = 0
) -> dict:
    """Get an artist's discography, one entry per album rather than per edition.

    Several types can be joined, as in "album|ep".
    """
    params: dict = {
        "artist": check_mbid(artist_mbid),
        # Like musicbrainz.org: leave out albums that only exist as bootlegs.
        "release-group-status": "website-default",
        "limit": max(1, min(limit, 100)),
        "offset": max(0, offset),
    }
    if type_:
        if not RELEASE_GROUP_TYPES.issuperset(type_.split("|")):
            raise ValueError(
                f"type must be one of: {', '.join(sorted(RELEASE_GROUP_TYPES))}"
            )
        params["type"] = type_
    data = await _get("/release-group", params)
    groups = [_release_group(g) for g in data.get("release-groups", [])]
    return {
        "count": data.get("release-group-count"),
        "offset": data.get("release-group-offset"),
        "release_groups": sorted(groups, key=lambda g: g.first_release_date or "9999"),
    }


async def get_recordings_by_isrc(isrc: str) -> list[MusicBrainzRecording]:
    """Find recordings by ISRC code.

    ISRC is the international standard recording code — useful for
    cross-referencing with Deezer/Spotify data.
    """
    isrc = isrc.replace("-", "").strip().upper()
    if not _ISRC_RE.fullmatch(isrc):
        raise ValueError(f"Invalid ISRC (e.g. GBDUW0000053 is expected): {isrc!r}")
    data = await _get(
        f"/isrc/{isrc}",
        {"inc": "artist-credits releases"},
        f"No MusicBrainz recording with ISRC {isrc}",
    )
    return [_recording(r) for r in data.get("recordings", [])]
