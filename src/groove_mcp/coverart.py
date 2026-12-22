"""Cover Art Archive tools for MCP.

Provides high-resolution cover art for MusicBrainz releases.
No authentication required.
API docs: https://coverartarchive.org/
"""

import httpx
from pydantic import BaseModel

from .cache import cached_get
from .config import settings

CAA_BASE = "https://coverartarchive.org"
USER_AGENT = "groove-mcp/0.1.0 (https://github.com/berettavexee/groove-mcp)"


class CoverArtImage(BaseModel):
    image: str  # URL to the full image
    thumbnail: str  # URL to the 250px thumbnail
    comment: str | None = None
    types: list[str] | None = None  # Front, Back, Booklet, Medium...
    front: bool = False
    back: bool = False


class CoverArtRelease(BaseModel):
    release: str  # Release MBID URL
    images: list[CoverArtImage]


async def get_cover_art(release_mbid: str) -> CoverArtRelease:
    """Get all cover art images for a MusicBrainz release (with caching).

    Args:
        release_mbid: MusicBrainz release MBID.
    """

    async def _fetch() -> dict:
        headers = {"User-Agent": USER_AGENT}
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{CAA_BASE}/release/{release_mbid}", headers=headers
            )
            resp.raise_for_status()
            return resp.json()

    if not settings.cache_enabled:
        data = await _fetch()
    else:
        data = await cached_get("coverart", f"/release/{release_mbid}", None, _fetch)

    return CoverArtRelease(
        release=data["release"],
        images=[CoverArtImage(**img) for img in data["images"]],
    )


async def get_cover_art_front(release_mbid: str, size: int = 500) -> str:
    """Get the front cover image URL for a release.

    Args:
        release_mbid: MusicBrainz release MBID.
        size: Image size in pixels (250 or 500).

    Returns:
        Direct URL to the front cover image.
    """
    size = 250 if size <= 250 else 500
    return f"{CAA_BASE}/release/{release_mbid}/front-{size}"


async def get_cover_art_by_release_group(release_group_mbid: str) -> CoverArtRelease:
    """Get cover art for a release group (all versions of an album, with caching).

    Args:
        release_group_mbid: MusicBrainz release group MBID.
    """

    async def _fetch() -> dict:
        headers = {"User-Agent": USER_AGENT}
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{CAA_BASE}/release-group/{release_group_mbid}", headers=headers
            )
            resp.raise_for_status()
            return resp.json()

    if not settings.cache_enabled:
        data = await _fetch()
    else:
        data = await cached_get(
            "coverart", f"/release-group/{release_group_mbid}", None, _fetch
        )

    return CoverArtRelease(
        release=data["release"],
        images=[CoverArtImage(**img) for img in data["images"]],
    )
