"""Internet Archive for MCP — live recordings and their metadata, no key.

archive.org exposes a public search API (advancedsearch.php) and a per-item
metadata API (/metadata/{identifier}). The Live Music Archive (collection "etree")
holds tens of thousands of concert recordings with setlists, taper and source
information, which no streaming catalog has.

Answers change rarely: searches are cached for a day, and items according to their age.
API docs: https://archive.org/developers/
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .errors import GrooveError, NotFoundError
from .http import ApiClient

ARCHIVE_BASE = "https://archive.org"

_api = ApiClient("archiveorg", "Internet Archive", ARCHIVE_BASE, min_interval=0.5)

MAX_RESULTS = 100

# Item metadata worth keeping; the rest is file listing noise.
_ITEM_FIELDS = (
    "identifier",
    "title",
    "creator",
    "date",
    "venue",
    "coverage",
    "source",
    "taper",
    "lineage",
    "setlist",
    "description",
    "collection",
    "addeddate",
    "publicdate",
)

_SEARCH_FIELDS = ("identifier", "title", "date", "venue", "source", "creator")


class ArchiveSearchResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    identifier: str
    title: str | None = None
    date: str | None = None
    artist: str | None = None
    venue: str | None = None
    source: str | None = None


class ArchiveItem(BaseModel):
    """Metadata of one archive.org item, e.g. a concert recording."""

    model_config = ConfigDict(populate_by_name=True)

    identifier: str
    title: str | None = None
    artist: str | None = Field(None, alias="creator")
    date: str | None = None
    venue: str | None = None
    location: str | None = Field(None, alias="coverage")
    source: str | None = None
    taper: str | None = None
    lineage: str | None = None
    setlist: str | None = None
    description: str | None = None
    collection: list[str] = []
    files_count: int | None = Field(None, alias="files_count")
    item_size: int | None = None
    url: str | None = None


def _check_search(data: Any) -> None:
    """Raise on errors, such as a bad query, which come with HTTP 200."""
    if "response" not in (data or {}):
        reason = (data or {}).get("error") or "no answer to this search"
        raise GrooveError(f"Internet Archive: {reason}")


def _trim_search(data: Any) -> dict:
    response = (data or {}).get("response") or {}
    return {
        "num_found": response.get("numFound"),
        "docs": [
            {k: v for k, v in doc.items() if k in _SEARCH_FIELDS}
            for doc in response.get("docs") or []
        ],
    }


async def search(query: str, collection: str = "etree", limit: int = 25) -> dict:
    """Search archive.org items, the Live Music Archive (etree) by default.

    The query is archive.org search syntax, e.g. 'creator:"Grateful Dead" AND date:1977*'.
    """
    params: dict[str, Any] = {
        "q": f"collection:{collection} AND ({query})"
        if query
        else f"collection:{collection}",
        "fl[]": list(_SEARCH_FIELDS),
        "rows": max(1, min(limit, MAX_RESULTS)),
        "output": "json",
    }
    data = await _api.get(
        "/advancedsearch.php", params, check=_check_search, transform=_trim_search
    )
    docs = [
        ArchiveSearchResult(
            identifier=doc["identifier"],
            title=_first(doc.get("title")),
            date=_first(doc.get("date")),
            artist=_first(doc.get("creator")),
            venue=_first(doc.get("venue")),
            source=_first(doc.get("source")),
        )
        for doc in data["docs"]
    ]
    return {"num_found": data["num_found"], "results": docs}


def _first(value: Any) -> Any:
    return value[0] if isinstance(value, list) and value else value


def _joined(value: Any) -> Any:
    """archive.org gives a list when a field has several values."""
    return "; ".join(map(str, value)) if isinstance(value, list) else value


def _trim_item(data: Any) -> dict:
    metadata = data["metadata"]
    trimmed = {k: _joined(metadata[k]) for k in _ITEM_FIELDS if k in metadata}
    collection = metadata.get("collection") or []
    trimmed["collection"] = [collection] if isinstance(collection, str) else collection
    trimmed["files_count"] = data.get("files_count")
    trimmed["item_size"] = data.get("item_size")
    trimmed["url"] = f"{ARCHIVE_BASE}/details/{metadata.get('identifier')}"
    return trimmed


async def get_item(identifier: str) -> ArchiveItem:
    """Full metadata of one archive.org item, e.g. an etree concert recording."""
    unknown = f"No archive.org item {identifier!r}"

    def check(data: Any) -> None:
        """An unknown item is an empty document, with HTTP 200."""
        if not ((data or {}).get("metadata") or {}).get("identifier"):
            raise NotFoundError(unknown)

    data = await _api.get(
        f"/metadata/{identifier.strip()}",
        check=check,
        transform=_trim_item,
        not_found=unknown,
    )
    return ArchiveItem(**data)
