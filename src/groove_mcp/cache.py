"""SQLite cache for groove-mcp.

Caches API responses to reduce latency, respect rate limits, and enable
offline access to previously fetched data: expired entries are kept for a
while and served when the API is unavailable.

TTL is adaptive based on content age when a release date is available:
- Content > 10 years old: 30 days (very stable, e.g. Discovery 2001)
- Content 5-10 years old: 7 days
- Content 1-5 years old: 24 hours
- Content < 1 year old: 1 hour
- Content < 1 month old: 15 minutes (very recent, data still in flux)

Only responses describing a single item are adaptive. Searches and lists use the
default TTL of their service: a new release must be able to show up in them.

What never changes has no TTL. The size of the cache is limited instead: the entries
that expire first are dropped first, so these ones are the last to go.
"""

import asyncio
import contextlib
import hashlib
import json
import logging
import math
import sqlite3
import time
from collections.abc import Awaitable, Callable, Iterable, Iterator
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import settings
from .errors import GrooveError

logger = logging.getLogger(__name__)

# Lifetime of what never changes, such as the ISRC of a track.
FOREVER = math.inf

# Default TTLs in seconds, per service (used when no release date is available)
DEFAULT_TTLS: dict[str, float] = {
    "deezer": 86400,  # 24 hours (ranks and availability change slowly)
    "lastfm": 3600,  # 1 hour (dynamic stats)
    "listenbrainz": 3600,  # 1 hour (dynamic stats)
    "listenbrainz_labs": 86400,  # 24 hours
    "musicbrainz": 604800,  # 7 days (stable metadata)
    "coverart": 604800,  # 7 days (stable images)
    "itunes": 86400,  # 24 hours
    "genius": 86400,  # 24 hours
    "lrclib": 2592000,  # 30 days (lyrics rarely change)
    "theaudiodb": 86400,  # 24 hours
    "wikipedia": 604800,  # 7 days
    "acousticbrainz": FOREVER,  # the audio of a recording is analyzed only once
    "apple": 86400,  # 24 hours, but charts are kept until midnight: see rest_of_day
    "shazam": 86400,  # same
    "kworb": 86400,  # same
    "archiveorg": 86400,  # 24 hours
    "anilist": 86400,  # 24 hours
    "vocadb": 86400,  # 24 hours
    "imslp": 604800,  # 7 days (stable wiki)
    "radiobrowser": 86400,  # 24 hours
    "fanarttv": 604800,  # 7 days (stable artwork)
    "discogs": 604800,  # 7 days (stable catalog)
}

# How long expired entries stay available as a fallback.
STALE_RETENTION = 90 * 86400

# Number of writes between two checks of the size of the cache.
WRITES_PER_CHECK = 200

# Adaptive TTL tiers based on content age (in seconds)
ADAPTIVE_TTL_TIERS: list[tuple[int, int]] = [
    # (max_age_seconds, ttl_seconds)
    (30 * 86400, 900),  # < 1 month: 15 min (very recent, data in flux)
    (365 * 86400, 3600),  # < 1 year: 1 hour
    (5 * 365 * 86400, 86400),  # < 5 years: 24 hours
    (10 * 365 * 86400, 604800),  # < 10 years: 7 days
    (999 * 365 * 86400, 2592000),  # >= 10 years: 30 days (very stable)
]


def compute_adaptive_ttl(release_date: str | None, default_ttl: float) -> float:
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
        "%Y-%m",  # 2001-03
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
        "first-release-date",
        "release_date_original",
    ]

    for field in date_fields:
        value = data.get(field)
        if value and isinstance(value, str):
            return value

    # Check nested objects (e.g. album.release_date in track responses). A list
    # holding a single item describes that item; longer ones are collections.
    for nested_key in ("album", "release", "recording", "song", "track"):
        nested = data.get(nested_key)
        if isinstance(nested, list) and len(nested) == 1:
            nested = nested[0]
        if isinstance(nested, dict):
            result = extract_release_date(nested)
            if result:
                return result

    return None


class Cache:
    """SQLite-backed cache for API responses."""

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = Path(db_path or settings.cache_db_path).expanduser()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # Autocommit; WAL lets several MCP clients share the same file.
        self._conn = sqlite3.connect(
            self.db_path, timeout=5.0, isolation_level=None, check_same_thread=False
        )
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._writes = 0
        self._init_db()

    def _init_db(self) -> None:
        """Create the cache table if needed and drop entries too old to serve."""
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS cache (
                key TEXT PRIMARY KEY,
                service TEXT NOT NULL,
                value TEXT NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            )
        """)
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_cache_expires ON cache(expires_at)"
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_cache_service ON cache(service)"
        )
        self._delete("expires_at < ?", time.time() - STALE_RETENTION)
        self._trim()

    def _used_bytes(self) -> int:
        """Size of the entries. The file keeps the space of the deleted ones."""
        pages, free, page_size = (
            self._conn.execute(f"PRAGMA {name}").fetchone()[0]
            for name in ("page_count", "freelist_count", "page_size")
        )
        return (pages - free) * page_size

    def _trim(self) -> None:
        """When the cache is too big, drop the entries that expire first.

        A tenth of the space is freed, so as not to start again too soon.
        """
        limit = settings.cache_max_mb * 1_000_000
        if limit <= 0 or self._used_bytes() <= limit:
            return
        # Best effort: another process may be using the file.
        with contextlib.suppress(sqlite3.OperationalError):
            while self._used_bytes() > 0.9 * limit:
                count = self._conn.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
                if not count:
                    break
                self._delete(
                    "key IN (SELECT key FROM cache ORDER BY expires_at LIMIT ?)",
                    count // 20 + 1,
                )

    def _delete(self, where: str = "1", *args: Any) -> int:
        return self._conn.execute(f"DELETE FROM cache WHERE {where}", args).rowcount

    def close(self) -> None:
        self._conn.close()

    def _make_key(self, service: str, endpoint: str, params: dict | None) -> str:
        """Generate a cache key from service, endpoint, and params."""
        params_str = json.dumps(params or {}, sort_keys=True)
        raw = f"{service}:{endpoint}:{params_str}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def lookup(
        self, service: str, endpoint: str, params: dict | None = None
    ) -> tuple[Any, float, float] | None:
        """Return (value, created_at, expires_at), even if the entry has expired."""
        row = self._conn.execute(
            "SELECT value, created_at, expires_at FROM cache WHERE key = ?",
            (self._make_key(service, endpoint, params),),
        ).fetchone()
        return None if row is None else (json.loads(row[0]), row[1], row[2])

    def get(
        self, service: str, endpoint: str, params: dict | None = None
    ) -> Any | None:
        """Get a cached value. Returns None if not found or expired."""
        entry = self.lookup(service, endpoint, params)
        if entry is None or time.time() > entry[2]:
            return None
        return entry[0]

    def set(
        self,
        service: str,
        endpoint: str,
        value: Any,
        params: dict | None = None,
        ttl: float | None = None,
    ) -> None:
        """Store a value in the cache with adaptive TTL.

        If the value contains a release date, the TTL is adjusted based
        on content age (older content = longer TTL).
        """
        if ttl is None:
            default_ttl = DEFAULT_TTLS.get(service, 86400)
            ttl = compute_adaptive_ttl(extract_release_date(value), default_ttl)

        now = time.time()
        self._conn.execute(
            """
            INSERT OR REPLACE INTO cache (key, service, value, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                self._make_key(service, endpoint, params),
                service,
                json.dumps(value, default=str, ensure_ascii=False),
                now,
                now + ttl,
            ),
        )
        self._writes += 1
        if self._writes % WRITES_PER_CHECK == 0:
            self._trim()

    def delete(self, service: str, endpoint: str, params: dict | None = None) -> bool:
        """Delete a specific cache entry. Returns True if deleted."""
        return self._delete("key = ?", self._make_key(service, endpoint, params)) > 0

    def clear(self, service: str | None = None) -> int:
        """Clear cache entries. If service is None, clears all. Returns count deleted."""
        count = self._delete("service = ?", service) if service else self._delete()
        # Best effort: another process may be using the file.
        with contextlib.suppress(sqlite3.OperationalError):
            self._conn.execute("VACUUM")
        return count

    def clear_expired(self) -> int:
        """Remove all expired entries. Returns count deleted."""
        return self._delete("expires_at < ?", time.time())

    def stats(self) -> dict[str, Any]:
        """Get cache statistics."""
        by_service = dict(
            self._conn.execute("SELECT service, COUNT(*) FROM cache GROUP BY service")
        )
        expired = self._conn.execute(
            "SELECT COUNT(*) FROM cache WHERE expires_at < ?", (time.time(),)
        ).fetchone()[0]
        total = sum(by_service.values())
        return {
            "total_entries": total,
            "valid_entries": total - expired,
            "expired_entries": expired,
            "by_service": by_service,
            "db_size_bytes": self.db_path.stat().st_size,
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


# Notes about expired data served during the current tool call.
_stale_notes: ContextVar[list[str] | None] = ContextVar("stale_notes", default=None)


@contextlib.contextmanager
def collect_stale_notes() -> Iterator[list[str]]:
    """Collect a note for each expired entry served inside the block."""
    notes: list[str] = []
    token = _stale_notes.set(notes)
    try:
        yield notes
    finally:
        _stale_notes.reset(token)


def _read(
    service: str, endpoint: str, params: dict | None = None
) -> tuple[Any, float, float] | None:
    """Entry of the cache, expired or not. A broken cache is an empty one."""
    try:
        return get_cache().lookup(service, endpoint, params)
    except (sqlite3.Error, OSError, ValueError) as exc:
        logger.warning("Cache read failed: %s", exc)
        return None


def _write(
    service: str, endpoint: str, value: Any, params: dict | None, ttl: float | None
) -> None:
    try:
        get_cache().set(service, endpoint, value, params, ttl)
    except (sqlite3.Error, OSError) as exc:
        logger.warning("Cache write failed: %s", exc)


# Whether an expired entry can replace the answer that is being fetched. There is then
# no need to insist when the service is saturated.
has_copy: ContextVar[bool] = ContextVar("has_copy", default=False)


@contextlib.contextmanager
def _with_copy(found: bool) -> Iterator[None]:
    token = has_copy.set(found or has_copy.get())
    try:
        yield
    finally:
        has_copy.reset(token)


_cache_only: ContextVar[bool] = ContextVar("cache_only", default=False)


@contextlib.contextmanager
def cache_only() -> Iterator[None]:
    """Make `cached_items` leave out what is not in the cache, or has expired."""
    token = _cache_only.set(True)
    try:
        yield
    finally:
        _cache_only.reset(token)


async def cached_items(
    service: str,
    endpoint: str,
    ids: Iterable[Any],
    fetch_fn: Callable[[list[Any]], Awaitable[dict[Any, Any]]],
    ttl: Callable[[Any], float],
    is_outdated: Callable[[Any], bool] = lambda _: False,
) -> tuple[dict[Any, Any], bool]:
    """Get many items at once, each one having its own cache entry.

    The same batch is hardly ever requested twice, but the same items are: only those
    that were never seen are fetched. When the API is unavailable, expired entries are
    used and the other items are left out. When all the items have such an entry, the API
    is asked only once.

    Args:
        service: Service name.
        endpoint: Prefix of the cache entries, which only have to be unique.
        ids: Identifiers of the items.
        fetch_fn: Fetches some items. Those absent from its result are not cached.
        ttl: Lifetime of a value, in seconds.
        is_outdated: Whether a value was saved by an older version, without all that is
            needed now. It is then used like an expired one.

    Returns:
        The items by identifier, and whether the API answered or was not needed.
    """
    items, expired, unknown = {}, {}, []
    must_insist = False
    for item_id in dict.fromkeys(ids):
        entry = (
            _read(service, f"{endpoint}/{item_id}") if settings.cache_enabled else None
        )
        if entry is not None and time.time() <= entry[2] and not is_outdated(entry[0]):
            items[item_id] = entry[0]
            continue
        unknown.append(item_id)
        if entry is not None:
            expired[item_id] = entry[0]
        if entry is None or is_outdated(entry[0]):
            must_insist = True
    if not unknown or _cache_only.get():
        return items, True

    try:
        with _with_copy(not must_insist):
            fetched = await fetch_fn(unknown)
    except GrooveError as exc:
        logger.warning("%s; %d items come from the cache", exc, len(expired))
        return items | expired, not must_insist
    if settings.cache_enabled:
        for item_id, value in fetched.items():
            _write(service, f"{endpoint}/{item_id}", value, None, ttl(value))
    return items | expired | fetched, True


def rest_of_day(_: Any = None) -> float:
    """Lifetime of the charts: each one is asked for once a day, until midnight here."""
    now = time.time()
    tomorrow = datetime.fromtimestamp(now).date() + timedelta(days=1)
    return datetime.combine(tomorrow, datetime.min.time()).timestamp() - now


def year_ttl(year: int | None) -> int:
    """Lifetime of a release year. The past does not change, but gaps get filled.

    A known year is asked again after a year, as catalogs correct their mistakes.
    """
    return 365 * 86400 if year else 7 * 86400


async def fetch_each(
    ids: Iterable[Any], fetch_fn: Callable[[Any], Awaitable[Any]]
) -> dict[Any, Any]:
    """Fetch items with a request for each, without those that the API refuses.

    Fails only when every request does. Suits the `fetch_fn` of `cached_items`.
    """
    ids = list(ids)
    answers = await asyncio.gather(*(fetch_fn(i) for i in ids), return_exceptions=True)
    failures = [a for a in answers if isinstance(a, BaseException)]
    for failure in failures:
        if not isinstance(failure, GrooveError):
            raise failure
    if failures and len(failures) == len(ids):
        raise failures[0]
    return {
        item_id: answer
        for item_id, answer in zip(ids, answers, strict=True)
        if not isinstance(answer, BaseException)
    }


async def cached_get(
    service: str,
    endpoint: str,
    params: dict | None,
    fetch_fn: Callable[[], Awaitable[Any]],
    ttl: float | Callable[[Any], float] | None = None,
) -> Any:
    """Get from cache or fetch and cache the result.

    When the API is unavailable, an expired entry is served instead of failing. The
    API is then asked only once, as waiting for a saturated service is hardly useful.
    A broken cache never prevents a request from being answered.

    Args:
        service: Service name (e.g. "deezer", "musicbrainz").
        endpoint: API endpoint path.
        params: Request parameters.
        fetch_fn: Async function to call on cache miss. Should return the data.
        ttl: Optional TTL override in seconds, which may depend on the result.
    """
    entry = _read(service, endpoint, params)
    if entry is not None and time.time() <= entry[2]:
        return entry[0]

    try:
        with _with_copy(entry is not None):
            result = await fetch_fn()
    except GrooveError as exc:
        if entry is None or not exc.retryable:
            raise
        saved = datetime.fromtimestamp(entry[1], timezone.utc).strftime("%Y-%m-%d")
        note = f"{exc}; using cached data from {saved}, which may be outdated."
        logger.warning(note)
        notes = _stale_notes.get()
        if notes is not None and note not in notes:
            notes.append(note)
        return entry[0]

    _write(service, endpoint, result, params, ttl(result) if callable(ttl) else ttl)
    return result
