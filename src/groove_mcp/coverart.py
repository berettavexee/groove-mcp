"""Cover Art Archive tools for MCP.

Provides high-resolution cover art for MusicBrainz releases.
No authentication required.
API docs: https://musicbrainz.org/doc/Cover_Art_Archive/API
"""

from pydantic import BaseModel, field_validator

from .http import ApiClient
from .musicbrainz import USER_AGENT, check_mbid

CAA_BASE = "https://coverartarchive.org"

# The archive answers with redirects to archive.org.
_api = ApiClient("coverart", "Cover Art Archive", CAA_BASE, user_agent=USER_AGENT)


def _https(url: str) -> str:
    return url.replace("http://", "https://", 1)


class CoverArtImage(BaseModel):
    image: str  # URL to the full image
    thumbnails: dict[str, str] = {}  # URLs by size in pixels: 250, 500, 1200
    comment: str | None = None
    types: list[str] | None = None  # Front, Back, Booklet, Medium...
    front: bool = False
    back: bool = False

    @field_validator("image")
    @classmethod
    def _secure_image(cls, value: str) -> str:
        return _https(value)

    @field_validator("thumbnails")
    @classmethod
    def _sized_thumbnails(cls, value: dict[str, str]) -> dict[str, str]:
        # "small" and "large" are legacy duplicates of 250 and 500.
        return {size: _https(url) for size, url in value.items() if size.isdigit()}


class CoverArtRelease(BaseModel):
    release: str  # Release MBID URL
    images: list[CoverArtImage]


async def _get(entity: str, mbid: str) -> CoverArtRelease:
    mbid = check_mbid(mbid)
    data = await _api.get(
        f"/{entity}/{mbid}", not_found=f"No cover art for {entity} {mbid}"
    )
    return CoverArtRelease(**data)


async def get_cover_art(release_mbid: str) -> CoverArtRelease:
    """Get all cover art images for a MusicBrainz release."""
    return await _get("release", release_mbid)


async def get_cover_art_by_release_group(release_group_mbid: str) -> CoverArtRelease:
    """Get cover art for a release group (all versions of an album)."""
    return await _get("release-group", release_group_mbid)


def front_cover_url(mbid: str, size: int = 500, entity: str = "release") -> str:
    """Build the front cover URL. It answers 404 when there is no cover.

    Args:
        mbid: MBID of the release or release group.
        size: Image size in pixels (250, 500 or 1200).
        entity: "release" or "release-group".
    """
    size = 250 if size <= 250 else 1200 if size >= 1200 else 500
    return f"{CAA_BASE}/{entity}/{check_mbid(mbid)}/front-{size}"
