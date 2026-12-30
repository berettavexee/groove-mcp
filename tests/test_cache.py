"""Tests for the SQLite cache module."""

import math
import tempfile
from pathlib import Path

import pytest

from groove_mcp.cache import (
    FOREVER,
    STALE_RETENTION,
    WRITES_PER_CHECK,
    Cache,
    cache_only,
    cached_get,
    cached_items,
    compute_adaptive_ttl,
    extract_release_date,
    get_cache,
    has_copy,
    year_ttl,
)
from groove_mcp.config import settings
from groove_mcp.errors import UpstreamUnavailableError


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


# --- Adaptive TTL tests ---


def test_compute_adaptive_ttl_old_album():
    """A 20+ year old album should get a very long TTL (30 days)."""
    ttl = compute_adaptive_ttl("2001-03-12", default_ttl=86400)
    assert ttl == 2592000  # 30 days


def test_compute_adaptive_ttl_recent_album():
    """A very recent album (< 1 month) should get a short TTL (15 min)."""
    from datetime import datetime, timedelta, timezone

    recent = (datetime.now(timezone.utc) - timedelta(days=10)).strftime("%Y-%m-%d")
    ttl = compute_adaptive_ttl(recent, default_ttl=86400)
    assert ttl == 900  # 15 minutes


def test_compute_adaptive_ttl_last_year():
    """An album from last year should get 1 hour TTL."""
    from datetime import datetime, timedelta, timezone

    last_year = (datetime.now(timezone.utc) - timedelta(days=200)).strftime("%Y-%m-%d")
    ttl = compute_adaptive_ttl(last_year, default_ttl=86400)
    assert ttl == 3600  # 1 hour


def test_compute_adaptive_ttl_3_years():
    """A 3-year-old album should get 24 hour TTL."""
    from datetime import datetime, timedelta, timezone

    three_years = (datetime.now(timezone.utc) - timedelta(days=3 * 365)).strftime(
        "%Y-%m-%d"
    )
    ttl = compute_adaptive_ttl(three_years, default_ttl=86400)
    assert ttl == 86400  # 24 hours


def test_compute_adaptive_ttl_7_years():
    """A 7-year-old album should get 7 day TTL."""
    from datetime import datetime, timedelta, timezone

    seven_years = (datetime.now(timezone.utc) - timedelta(days=7 * 365)).strftime(
        "%Y-%m-%d"
    )
    ttl = compute_adaptive_ttl(seven_years, default_ttl=86400)
    assert ttl == 604800  # 7 days


def test_compute_adaptive_ttl_no_date():
    """Without a release date, should fall back to default TTL."""
    ttl = compute_adaptive_ttl(None, default_ttl=86400)
    assert ttl == 86400


def test_compute_adaptive_ttl_invalid_date():
    """With an unparseable date, should fall back to default TTL."""
    ttl = compute_adaptive_ttl("not-a-date", default_ttl=86400)
    assert ttl == 86400


def test_compute_adaptive_ttl_year_only():
    """Should parse year-only dates."""
    ttl = compute_adaptive_ttl("2001", default_ttl=86400)
    assert ttl == 2592000  # 30 days (old content)


def test_extract_release_date_direct():
    """Should extract release_date from a flat dict."""
    data = {"title": "Discovery", "release_date": "2001-03-12"}
    assert extract_release_date(data) == "2001-03-12"


def test_extract_release_date_nested():
    """Should extract release_date from nested album object."""
    data = {
        "title": "One More Time",
        "album": {"title": "Discovery", "release_date": "2001-03-12"},
    }
    assert extract_release_date(data) == "2001-03-12"


def test_extract_release_date_itunes_format():
    """Should extract releaseDate (iTunes camelCase)."""
    data = {"trackName": "One More Time", "releaseDate": "2001-03-12T00:00:00Z"}
    assert extract_release_date(data) == "2001-03-12T00:00:00Z"


def test_extract_release_date_theaudiodb_format():
    """Should extract intYearReleased (TheAudioDB format)."""
    data = {"strAlbum": "Discovery", "intYearReleased": "2001"}
    assert extract_release_date(data) == "2001"


def test_extract_release_date_missing():
    """Should return None when no date field is present."""
    data = {"title": "Unknown", "artist": "Nobody"}
    assert extract_release_date(data) is None


def test_cache_set_with_adaptive_ttl(temp_cache):
    """Cache.set should use adaptive TTL when release date is present."""
    # Old album — should get 30 day TTL
    old_data = {"title": "Discovery", "release_date": "2001-03-12"}
    temp_cache.set("deezer", "/album/old", old_data)

    # Verify it's cached (not expired)
    result = temp_cache.get("deezer", "/album/old")
    assert result is not None
    assert result["title"] == "Discovery"


def test_cache_set_without_date_uses_default(temp_cache):
    """Cache.set without release date should use service default TTL."""
    data = {"title": "Unknown"}
    temp_cache.set("deezer", "/track/unknown", data)

    result = temp_cache.get("deezer", "/track/unknown")
    assert result is not None


# --- Freshness of real response shapes ---


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"first-release-date": "2000-11-13"}, "2000-11-13"),  # MusicBrainz
        ({"song": {"release_date": "2001-03-12"}}, "2001-03-12"),  # Genius
        ({"album": [{"intYearReleased": "2001"}]}, "2001"),  # TheAudioDB, one album
        # Lists must not live long: a new release may show up in them.
        ({"album": [{"intYearReleased": "1997"}, {"intYearReleased": "2001"}]}, None),
        ({"results": [{"releaseDate": "2001-03-12T08:00:00Z"}]}, None),
        ([{"release_date": "2001-03-12"}], None),
    ],
)
def test_extract_release_date_from_real_shapes(data, expected):
    assert extract_release_date(data) == expected


def test_year_and_month_dates():
    assert compute_adaptive_ttl("2001-03", default_ttl=1) == 2592000


def test_expired_entries_are_kept_as_a_fallback(temp_cache):
    temp_cache.set("deezer", "/track/1", {"a": 1}, ttl=-10)

    assert temp_cache.get("deezer", "/track/1") is None
    assert temp_cache.lookup("deezer", "/track/1")[0] == {"a": 1}


def test_very_old_entries_are_dropped_on_startup(tmp_path):
    path = str(tmp_path / "old.db")
    first = Cache(path)
    first.set("deezer", "/old", {"a": 1}, ttl=-STALE_RETENTION - 10)
    first.set("deezer", "/recent", {"a": 1}, ttl=-10)
    first.close()

    second = Cache(path)

    assert second.lookup("deezer", "/old") is None
    assert second.lookup("deezer", "/recent") is not None


async def test_an_unusable_cache_does_not_prevent_answers(tmp_path, monkeypatch):
    (tmp_path / "file").write_text("not a directory")
    monkeypatch.setattr(settings, "cache_db_path", str(tmp_path / "file" / "cache.db"))

    async def fetch():
        return {"a": 1}

    assert await cached_get("deezer", "/x", None, fetch) == {"a": 1}


async def test_items_are_cached_one_by_one():
    calls = []

    async def fetch(ids):
        calls.append(ids)
        return {i: i * 10 if i != 3 else None for i in ids if i != 4}

    async def get(*ids):
        return await cached_items("test", "/x", ids, fetch, ttl=lambda _: 60)

    assert await get(1, 2) == ({1: 10, 2: 20}, True)
    assert await get(2, 3, 3, 4) == ({2: 20, 3: None}, True)
    assert await get(4, 3, 1) == ({1: 10, 3: None}, True)
    assert calls == [[1, 2], [3, 4], [4]]  # absent from the answer: asked again


async def test_only_the_cache_may_be_used():
    async def fetch(ids):
        raise AssertionError("unexpected request")

    get_cache().set("test", "/x/1", 10, ttl=60)
    get_cache().set("test", "/x/2", 20, ttl=-60)

    with cache_only():
        items = await cached_items("test", "/x", [1, 2, 3], fetch, ttl=lambda _: 60)

    assert items == ({1: 10}, True)


async def test_expired_items_help_when_the_api_is_down():
    async def fetch(ids):
        raise UpstreamUnavailableError("down")

    get_cache().set("test", "/x/1", 10, ttl=60)
    get_cache().set("test", "/x/2", 20, ttl=-60)

    items = await cached_items("test", "/x", [1, 2, 3], fetch, ttl=lambda _: 60)

    assert items == ({1: 10, 2: 20}, False)


async def test_nothing_is_missing_when_all_the_items_have_an_expired_copy():
    async def fetch(ids):
        assert has_copy.get()
        raise UpstreamUnavailableError("down")

    get_cache().set("test", "/x/1", 10, ttl=60)
    get_cache().set("test", "/x/2", None, ttl=-60)

    items = await cached_items("test", "/x", [1, 2], fetch, ttl=lambda _: 60)

    assert items == ({1: 10, 2: None}, True)
    assert not has_copy.get()


@pytest.mark.parametrize("ids", [[1, 2], [1, 3]])
async def test_a_missing_or_incomplete_item_is_worth_insisting(ids):
    async def fetch(ids):
        assert not has_copy.get()
        raise UpstreamUnavailableError("down")

    get_cache().set("test", "/x/1", "new format", ttl=-60)
    get_cache().set("test", "/x/3", "old format", ttl=60)

    _, answered = await cached_items(
        "test", "/x", ids, fetch, lambda _: 60, lambda value: value == "old format"
    )

    assert not answered


async def test_the_lifetime_may_depend_on_the_answer():
    async def fetch():
        return {"data": []}

    await cached_get("test", "/x", None, fetch, ttl=lambda r: 60 if r["data"] else 5)

    _, created_at, expires_at = get_cache().lookup("test", "/x")
    assert expires_at - created_at == pytest.approx(5)


def test_what_never_changes_does_not_expire(tmp_path):
    path = str(tmp_path / "cache.db")
    first = Cache(path)
    first.set("deezer", "/identity/1", {"isrc": "X"}, ttl=FOREVER)
    first.clear_expired()
    first.close()

    second = Cache(path)

    assert second.get("deezer", "/identity/1") == {"isrc": "X"}
    assert second.lookup("deezer", "/identity/1")[2] == math.inf


def test_known_years_last_longer_than_unknown_ones():
    assert year_ttl(1997) == 365 * 86400
    assert year_ttl(None) == 7 * 86400


def fill(cache, count, start=0):
    """Write lists of 10 kB, the first ones being those that expire first."""
    for i in range(start, start + count):
        cache.set("deezer", f"/list/{i}", "x" * 10_000, ttl=60 + i)


def test_a_cache_that_is_too_big_drops_what_expires_first(temp_cache, monkeypatch):
    monkeypatch.setattr(settings, "cache_max_mb", 1)
    temp_cache.set("deezer", "/identity/1", "invariant", ttl=FOREVER)
    temp_cache.set("deezer", "/expired", "old", ttl=-60)

    fill(temp_cache, WRITES_PER_CHECK - 2)

    assert temp_cache._used_bytes() <= 1_000_000
    assert temp_cache.get("deezer", "/identity/1") == "invariant"
    assert temp_cache.lookup("deezer", "/expired") is None
    assert temp_cache.get("deezer", "/list/0") is None
    assert temp_cache.get("deezer", f"/list/{WRITES_PER_CHECK - 3}") is not None
    assert temp_cache.stats()["total_entries"] > 50  # not more than needed


def test_the_file_stops_growing(temp_cache, monkeypatch):
    monkeypatch.setattr(settings, "cache_max_mb", 1)
    pages = []

    for turn in range(4):
        fill(temp_cache, WRITES_PER_CHECK, start=turn * WRITES_PER_CHECK)
        pages.append(temp_cache._conn.execute("PRAGMA page_count").fetchone()[0])

    # The space of the entries that were dropped is used again.
    assert pages[-1] <= pages[1] * 1.1


def test_the_size_is_checked_on_startup_too(tmp_path, monkeypatch):
    path = str(tmp_path / "cache.db")
    monkeypatch.setattr(settings, "cache_max_mb", 0)  # no limit
    first = Cache(path)
    fill(first, WRITES_PER_CHECK)
    assert first.stats()["total_entries"] == WRITES_PER_CHECK
    first.close()

    monkeypatch.setattr(settings, "cache_max_mb", 1)

    assert Cache(path)._used_bytes() <= 1_000_000
