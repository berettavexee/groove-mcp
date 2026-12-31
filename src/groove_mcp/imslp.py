"""IMSLP for MCP — the International Music Score Library Project, no key.

IMSLP is a MediaWiki, so it has the standard MediaWiki API at
https://imslp.org/api.php, no key required (a descriptive User-Agent is, as on
any MediaWiki). It holds public-domain scores: search returns work pages, e.g.
"Nocturne in E minor, Op.72 No.1 (Chopin, Frédéric)".

Answers are stable: cached for a week.
API docs: https://imslp.org/wiki/IMSLP:API
"""

import re
from typing import Any
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict

from . import __version__
from .errors import GrooveError
from .http import ApiClient

IMSLP_BASE = "https://imslp.org"
USER_AGENT = f"groove-mcp/{__version__} (https://github.com/berettavexee/groove-mcp)"

# MediaWiki asks for one request per second and a descriptive User-Agent.
_api = ApiClient("imslp", "IMSLP", IMSLP_BASE, min_interval=1.1, user_agent=USER_AGENT)

MAX_RESULTS = 50

# Namespaces of the wiki. The page of a composer is a category, which lists the works.
_NAMESPACES = {"work": "0", "composer": "14"}

_TAG_RE = re.compile(r"<[^>]+>")


class ImslpResult(BaseModel):
    """One IMSLP page found by the wiki search, usually a score or a composer."""

    model_config = ConfigDict(populate_by_name=True)

    page_id: int | None = None
    title: str
    snippet: str | None = None  # search excerpt, HTML stripped
    url: str | None = None


def _check(data: Any) -> None:
    """Raise on errors, which MediaWiki returns with HTTP 200."""
    error = (data or {}).get("error")
    if error:
        raise GrooveError(f"IMSLP: {error.get('info') or error.get('code')}")


def _trim(data: Any) -> list[dict]:
    results = []
    for item in ((data or {}).get("query") or {}).get("search") or []:
        title = item.get("title") or ""
        snippet = _TAG_RE.sub("", item.get("snippet") or "") or None
        results.append(
            {
                "page_id": item.get("pageid"),
                "title": title.removeprefix("Category:"),
                "snippet": snippet,
                "url": f"{IMSLP_BASE}/wiki/{quote(title.replace(' ', '_'))}",
            }
        )
    return results


async def search(query: str, kind: str = "work", limit: int = 10) -> list[ImslpResult]:
    """Search IMSLP by free text, for works (with their scores) or for composers."""
    if kind not in _NAMESPACES:
        raise ValueError(f"kind must be one of: {', '.join(_NAMESPACES)}")
    data = await _api.get(
        "/api.php",
        {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srnamespace": _NAMESPACES[kind],
            "srlimit": max(1, min(limit, MAX_RESULTS)),
            "format": "json",
            "formatversion": "2",
        },
        check=_check,
        transform=_trim,
    )
    return [ImslpResult(**r) for r in data]
