"""SQLite cache for groove-mcp.

Caches API responses to reduce latency, respect rate limits, and enable
offline access to previously fetched data.

TTL is adaptive based on content age when a release date is available:
- Content > 10 years old: 30 days (very stable, e.g. Discovery 2001)
- Content 5-10 years old: 7 days
- Content 1-5 years old: 24 hours
- Content < 1 year old: 1 hour
- Content < 1 month old: 15 minutes (very recent, data still in flux)

Services without release date info fall back to default TTLs.
"""

import hashlib
import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import settings

# Default TTLs in seconds, per service (used when no release date is available)
DEFAULT_TTLS: dict[str, int] = {
    "deezer": 3600,  # 1 hour (mutable ranks, fans and availability)
    "lastfm": 3600,  # 1 hour (dynamic stats)
    "listenbrainz": 3600,  # 1 hour (dynamic stats)
    "listenbrainz_labs": 86400,  # 24 hours
    "musicbrainz": 604800,  # 7 days (stable metadata)
    "coverart": 604800,  # 7 days (stable images)
    "itunes": 86400,  # 24 hours
    "genius": 86400,  # 24 hours
    "lrclib": 2592000,  # 30 days (lyrics rarely change)
    "theaudiodb": 86400,  # 24 hours
}

# Adaptive TTL tiers based on content age (in seconds)
ADAPTIVE_TTL_TIERS: list[tuple[int, int]] = [
    # (max_age_seconds, ttl_seconds)
    (30 * 86400, 900),  # < 1 month: 15 min (very recent, data in flux)
    (365 * 86400, 3600),  # < 1 year: 1 hour
    (5 * 365 * 86400, 86400),  # < 5 years: 24 hours
    (10 * 365 * 86400, 604800),  # < 10 years: 7 days
    (999 * 365 * 86400, 2592000),  # >= 10 years: 30 days (very stable)
]


def compute_adaptive_ttl(release_date: str | None, default_ttl: int) -> int:
    """Compute TTL based on content age from release date.

    Args:
        release_date: ISO date string (e.g. "2001-03-12", "2001", "12 March 2001").
        default_ttl: Fallback TTL if date can't be parsed.

    Returns:
        TTL in seconds, adjusted for content age.
    """
    if not release_date:
        return default_ttl

    age_seconds = _parse_age(release_date)
    if age_seconds is None:
        return default_ttl

    for max_age, ttl in ADAPTIVE_TTL_TIERS:
        if age_seconds < max_age:
            return ttl

    return ADAPTIVE_TTL_TIERS[-1][1]  # Oldest tier


def _parse_age(date_str: str) -> int | None:
    """Parse a date string and return age in seconds. Returns None on failure."""
    now = datetime.now(timezone.utc)

    # Try various date formats
    formats = [
        "%Y-%m-%d",  # 2001-03-12
        "%Y-%m-%dT%H:%M:%SZ",  # 2001-03-12T00:00:00Z
        "%Y-%m-%dT%H:%M:%S",  # 2001-03-12T00:00:00
        "%Y",  # 2001
        "%d %B %Y",  # 12 March 2001
        "%B %d, %Y",  # March 12, 2001
    ]

    for fmt in formats:
        try:
            dt = datetime.strptime(date_str, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age = (now - dt).total_seconds()
            return max(0, int(age))  # Don't return negative age
        except ValueError:
            continue

    return None


def extract_release_date(data: Any) -> str | None:
    """Extract release date from API response data.

    Looks for common field names across different services.
    """
    if not isinstance(data, dict):
        return None

    # Common release date field names across services
    date_fields = [
        "release_date",
        "releaseDate",
        "release_date_for_display",
        "date",
        "intYearReleased",
        "year",
        "first_release_date",
        "release_date_original",
    ]

    for field in date_fields:
        value = data.get(field)
        if value and isinstance(value, str):
            return value

    # Check nested objects (e.g. album.release_date in track responses)
    for nested_key in ("album", "release", "recording"):
        nested = data.get(nested_key)
        if isinstance(nested, dict):
            result = extract_release_date(nested)
            if result:
                return result

    return None


class Cache:
    """SQLite-backed cache for API responses."""

    def __init__(self, db_path: str | None = None) -> None:
        if db_path is None:
            db_path = settings.cache_db_path
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        """Create the cache table if it doesn't exist."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS cache (
                    key TEXT PRIMARY KEY,
                    service TEXT NOT NULL,
                    value TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_cache_expires
                ON cache(expires_at)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_cache_service
                ON cache(service)
            """)
            conn.commit()

    def _make_key(self, service: str, endpoint: str, params: dict | None) -> str:
        """Generate a cache key from service, endpoint, and params."""
        params_str = json.dumps(params or {}, sort_keys=True)
        raw = f"{service}:{endpoint}:{params_str}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def get(
        self, service: str, endpoint: str, params: dict | None = None
    ) -> Any | None:
        """Get a cached value. Returns None if not found or expired."""
        key = self._make_key(service, endpoint, params)
        now = time.time()

        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT value, expires_at FROM cache WHERE key = ?", (key,)
            ).fetchone()

        if row is None:
            return None

        value_json, expires_at = row
        if now > expires_at:
            # Expired — delete and return None
            self.delete(service, endpoint, params)
            return None

        return json.loads(value_json)

    def set(
        self,
        service: str,
        endpoint: str,
        value: Any,
        params: dict | None = None,
        ttl: int | None = None,
    ) -> None:
        """Store a value in the cache with adaptive TTL.

        If the value contains a release date, the TTL is adjusted based
        on content age (older content = longer TTL).
        """
        key = self._make_key(service, endpoint, params)

        if ttl is None:
            default_ttl = DEFAULT_TTLS.get(service, 86400)
            release_date = extract_release_date(value)
            ttl = compute_adaptive_ttl(release_date, default_ttl)

        now = time.time()
        expires_at = now + ttl

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO cache (key, service, value, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (key, service, json.dumps(value, default=str), now, expires_at),
            )
            conn.commit()

    def delete(self, service: str, endpoint: str, params: dict | None = None) -> bool:
        """Delete a specific cache entry. Returns True if deleted."""
        key = self._make_key(service, endpoint, params)
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("DELETE FROM cache WHERE key = ?", (key,))
            conn.commit()
            return cursor.rowcount > 0

    def clear(self, service: str | None = None) -> int:
        """Clear cache entries. If service is None, clears all. Returns count deleted."""
        with sqlite3.connect(self.db_path) as conn:
            if service:
                cursor = conn.execute("DELETE FROM cache WHERE service = ?", (service,))
            else:
                cursor = conn.execute("DELETE FROM cache")
            conn.commit()
            return cursor.rowcount

    def clear_expired(self) -> int:
        """Remove all expired entries. Returns count deleted."""
        now = time.time()
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("DELETE FROM cache WHERE expires_at < ?", (now,))
            conn.commit()
            return cursor.rowcount

    def stats(self) -> dict[str, Any]:
        """Get cache statistics."""
        now = time.time()
        with sqlite3.connect(self.db_path) as conn:
            total = conn.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
            expired = conn.execute(
                "SELECT COUNT(*) FROM cache WHERE expires_at < ?", (now,)
            ).fetchone()[0]
            valid = total - expired

            by_service = {}
            for row in conn.execute(
                "SELECT service, COUNT(*) FROM cache GROUP BY service"
            ).fetchall():
                by_service[row[0]] = row[1]

            # Calculate total size
            size_bytes = self.db_path.stat().st_size if self.db_path.exists() else 0

        return {
            "total_entries": total,
            "valid_entries": valid,
            "expired_entries": expired,
            "by_service": by_service,
            "db_size_bytes": size_bytes,
            "db_path": str(self.db_path),
        }


# Global cache instance
_cache: Cache | None = None


def get_cache() -> Cache:
    """Get the global cache instance (lazy initialization)."""
    global _cache
    if _cache is None:
        _cache = Cache()
    return _cache


async def cached_get(
    service: str,
    endpoint: str,
    params: dict | None,
    fetch_fn,
    ttl: int | None = None,
) -> Any:
    """Get from cache or fetch and cache the result.

    Args:
        service: Service name (e.g. "deezer", "musicbrainz").
        endpoint: API endpoint path.
        params: Request parameters.
        fetch_fn: Async function to call on cache miss. Should return the data.
        ttl: Optional TTL override in seconds.
    """
    cache = get_cache()

    # Try cache first
    cached = cache.get(service, endpoint, params)
    if cached is not None:
        return cached

    # Cache miss — fetch from API
    result = await fetch_fn()

    # Store in cache
    cache.set(service, endpoint, result, params, ttl)

    return result
