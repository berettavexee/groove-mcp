"""Tests for Cover Art Archive tools."""

from unittest.mock import AsyncMock, patch

import pytest

from groove_mcp.coverart import (
    CoverArtRelease,
    get_cover_art,
    get_cover_art_front,
)


@pytest.fixture
def mock_httpx():
    with patch("groove_mcp.coverart.httpx.AsyncClient") as mock:
        client = AsyncMock()
        mock.return_value.__aenter__.return_value = client
        yield client


async def test_get_cover_art(mock_httpx):
    mock_httpx.get.return_value = AsyncMock(
        json=lambda: {
            "release": "https://musicbrainz.org/release/abc-123",
            "images": [
                {
                    "image": "https://coverartarchive.org/release/abc-123/1-1234.jpg",
                    "thumbnail": "https://coverartarchive.org/release/abc-123/1-250.jpg",
                    "types": ["Front"],
                    "front": True,
                    "back": False,
                },
                {
                    "image": "https://coverartarchive.org/release/abc-123/2-1234.jpg",
                    "thumbnail": "https://coverartarchive.org/release/abc-123/2-250.jpg",
                    "types": ["Back"],
                    "front": False,
                    "back": True,
                },
            ],
        },
        raise_for_status=lambda: None,
    )

    result = await get_cover_art("abc-123")
    assert isinstance(result, CoverArtRelease)
    assert len(result.images) == 2
    assert result.images[0].front is True
    assert result.images[1].back is True


async def test_get_cover_art_front():
    url = await get_cover_art_front("abc-123", 500)
    assert url == "https://coverartarchive.org/release/abc-123/front-500"

    url = await get_cover_art_front("abc-123", 250)
    assert url == "https://coverartarchive.org/release/abc-123/front-250"

    # Sizes other than 250/500 default to 500
    url = await get_cover_art_front("abc-123", 1000)
    assert url == "https://coverartarchive.org/release/abc-123/front-500"
