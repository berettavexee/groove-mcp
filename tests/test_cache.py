"""Tests for the SQLite cache module."""

import tempfile
from pathlib import Path

import pytest

from groove_mcp.cache import Cache, cached_get


@pytest.fixture
def temp_cache():
    """Create a temporary cache for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = str(Path(tmpdir) / "test_cache.db")
        cache = Cache(db_path)
        yield cache


def test_cache_set_and_get(temp_cache):
    """Test basic set and get operations."""
    temp_cache.set("deezer", "/track/123", {"title": "Test Song"})
    result = temp_cache.get("deezer", "/track/123")
    assert result == {"title": "Test Song"}


def test_cache_miss(temp_cache):
    """Test that missing keys return None."""
    result = temp_cache.get("deezer", "/nonexistent")
    assert result is None


def test_cache_expiration(temp_cache):
    """Test that expired entries are not returned."""
    # Set with a very short TTL
    temp_cache.set("deezer", "/track/123", {"title": "Test"}, ttl=0)
    # Should be expired immediately
    result = temp_cache.get("deezer", "/track/123")
    assert result is None


def test_cache_params_in_key(temp_cache):
    """Test that different params create different cache entries."""
    temp_cache.set("deezer", "/search", {"result": "A"}, params={"q": "test1"})
    temp_cache.set("deezer", "/search", {"result": "B"}, params={"q": "test2"})

    result_a = temp_cache.get("deezer", "/search", params={"q": "test1"})
    result_b = temp_cache.get("deezer", "/search", params={"q": "test2"})

    assert result_a == {"result": "A"}
    assert result_b == {"result": "B"}


def test_cache_delete(temp_cache):
    """Test deleting a specific entry."""
    temp_cache.set("deezer", "/track/123", {"title": "Test"})
    assert temp_cache.get("deezer", "/track/123") is not None

    deleted = temp_cache.delete("deezer", "/track/123")
    assert deleted is True
    assert temp_cache.get("deezer", "/track/123") is None


def test_cache_clear_all(temp_cache):
    """Test clearing all entries."""
    temp_cache.set("deezer", "/track/1", {"a": 1})
    temp_cache.set("musicbrainz", "/artist/1", {"b": 2})

    count = temp_cache.clear()
    assert count == 2
    assert temp_cache.get("deezer", "/track/1") is None
    assert temp_cache.get("musicbrainz", "/artist/1") is None


def test_cache_clear_by_service(temp_cache):
    """Test clearing entries for a specific service."""
    temp_cache.set("deezer", "/track/1", {"a": 1})
    temp_cache.set("musicbrainz", "/artist/1", {"b": 2})

    count = temp_cache.clear("deezer")
    assert count == 1
    assert temp_cache.get("deezer", "/track/1") is None
    assert temp_cache.get("musicbrainz", "/artist/1") is not None


def test_cache_clear_expired(temp_cache):
    """Test clearing only expired entries."""
    # Valid entry
    temp_cache.set("deezer", "/track/1", {"a": 1}, ttl=3600)
    # Expired entry
    temp_cache.set("deezer", "/track/2", {"b": 2}, ttl=0)

    count = temp_cache.clear_expired()
    assert count == 1
    assert temp_cache.get("deezer", "/track/1") is not None


def test_cache_stats(temp_cache):
    """Test cache statistics."""
    temp_cache.set("deezer", "/track/1", {"a": 1})
    temp_cache.set("deezer", "/track/2", {"b": 2})
    temp_cache.set("musicbrainz", "/artist/1", {"c": 3})

    stats = temp_cache.stats()
    assert stats["total_entries"] == 3
    assert stats["valid_entries"] == 3
    assert stats["by_service"]["deezer"] == 2
    assert stats["by_service"]["musicbrainz"] == 1


async def test_cached_get_miss_then_hit(temp_cache):
    """Test that cached_get fetches on miss and returns cached on hit."""
    from groove_mcp import cache as cache_module

    # Override the global cache
    cache_module._cache = temp_cache

    call_count = 0

    async def fake_fetch():
        nonlocal call_count
        call_count += 1
        return {"data": "fetched"}

    # First call — cache miss, should fetch
    result1 = await cached_get("test", "/endpoint", None, fake_fetch)
    assert result1 == {"data": "fetched"}
    assert call_count == 1

    # Second call — cache hit, should NOT fetch
    result2 = await cached_get("test", "/endpoint", None, fake_fetch)
    assert result2 == {"data": "fetched"}
    assert call_count == 1  # Still 1, no additional fetch

    # Reset global cache
    cache_module._cache = None
