"""SQLite cache for groove-mcp.

Caches API responses to reduce latency, respect rate limits, and enable
offline access to previously fetched data.

Each service has a configurable TTL (time-to-live):
- Stable metadata (MusicBrainz, Cover Art): 7 days
- Semi-stable metadata (Deezer, iTunes, Genius): 24 hours
- Dynamic stats (ListenBrainz, Last.fm): 1 hour
- Lyrics (LRCLIB): 30 days (rarely change)
"""

import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Any

from .config import settings

# Default TTLs in seconds, per service
DEFAULT_TTLS: dict[str, int] = {
    "deezer": 86400,  # 24 hours
    "lastfm": 3600,  # 1 hour (dynamic stats)
    "listenbrainz": 3600,  # 1 hour (dynamic stats)
    "musicbrainz": 604800,  # 7 days (stable metadata)
    "coverart": 604800,  # 7 days (stable images)
    "itunes": 86400,  # 24 hours
    "genius": 86400,  # 24 hours
    "lrclib": 2592000,  # 30 days (lyrics rarely change)
    "theaudiodb": 86400,  # 24 hours
}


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
        """Store a value in the cache."""
        key = self._make_key(service, endpoint, params)
        if ttl is None:
            ttl = DEFAULT_TTLS.get(service, 86400)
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
