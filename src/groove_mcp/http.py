"""Shared HTTP layer: pooling, rate limiting, retries, caching and safe errors."""

import asyncio
import logging
import math
import time
import weakref
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import httpx

from .cache import cached_get, has_copy
from .config import settings
from .errors import GrooveError, NotFoundError, UpstreamUnavailableError

# httpx logs full URLs at INFO, including the API keys some services put there.
logging.getLogger("httpx").setLevel(logging.WARNING)

DEFAULT_USER_AGENT = "music-metadata-mcp/1.0"
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_ATTEMPTS = 4
# When the server says when to come back. MusicBrainz sheds load this way: it may
# refuse most requests for a while, at once, and ask to retry after a second.
MAX_INVITED_ATTEMPTS = 8
RETRY_BUDGET = 25.0  # seconds; MCP clients often give up after a minute
MAX_RETRY_AFTER = 10.0
# Time given to the only attempt that is made when the cache has an expired answer.
COPY_PATIENCE = 8.0

_sleep = asyncio.sleep  # replaced in tests
clock = time.monotonic  # replaced in tests

_deadline: ContextVar[float] = ContextVar("deadline", default=math.inf)


@contextmanager
def time_limit(seconds: float) -> Iterator[None]:
    """Make the requests of a block fail when they are not answered in time.

    Unlike with a timeout around the block, the answers received so far are used, and
    cached. Inside another limit, this one can only be shorter.
    """
    token = _deadline.set(min(_deadline.get(), clock() + seconds))
    try:
        yield
    finally:
        _deadline.reset(token)


# Failures still allowed to each service, within `give_up_after`.
_patience: ContextVar[dict[str, int] | None] = ContextVar("patience", default=None)


@contextmanager
def give_up_after(service: str, failures: int) -> Iterator[None]:
    """Stop asking a service once it left this many requests of a block unanswered.

    The next ones fail at once, unless the cache has a copy, even an expired one.
    """
    token = _patience.set({service: failures})
    try:
        yield
    finally:
        _patience.reset(token)


def give_up(service: str) -> None:
    """Stop asking a service, until the end of the `give_up_after` block."""
    if patience := _patience.get():
        patience[service] = 0


_clients: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = (
    weakref.WeakKeyDictionary()
)


def _build_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(20.0, connect=10.0),
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
    )


def _shared_client() -> httpx.AsyncClient:
    """One client per event loop, so connections are reused between calls."""
    loop = asyncio.get_running_loop()
    client = _clients.get(loop)
    if client is None or client.is_closed:
        client = _clients[loop] = _build_client()
    return client


async def close_client() -> None:
    client = _clients.pop(asyncio.get_running_loop(), None)
    if client is not None:
        await client.aclose()


class ApiClient:
    """Read-only JSON client for one service.

    Args:
        service: Cache namespace, also used to pick the default TTL.
        label: Human-readable name used in error messages.
        base_url: Prefix of every request.
        min_interval: Minimum delay in seconds between two requests.
        headers: Called for each request, so credentials are read lazily.
        user_agent: Overrides the generic User-Agent.
        follow_redirects: Whether redirects are followed or rejected.
    """

    def __init__(
        self,
        service: str,
        label: str,
        base_url: str,
        *,
        min_interval: float = 0.0,
        headers: Callable[[], dict[str, str]] | None = None,
        user_agent: str = DEFAULT_USER_AGENT,
        follow_redirects: bool = True,
    ) -> None:
        self.service = service
        self.label = label
        self.base_url = base_url
        self.min_interval = min_interval
        self._headers = headers
        self._user_agent = user_agent
        self._follow_redirects = follow_redirects
        self._next_slot = 0.0

    async def get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        secret_params: dict[str, str] | None = None,
        secret_path: str = "",
        check: Callable[[Any], None] | None = None,
        transform: Callable[[Any], Any] | None = None,
        ttl: float | Callable[[Any], float] | None = None,
        cache: bool = True,
        not_found: str | None = None,
    ) -> Any:
        """GET a JSON document, from the cache when possible.

        Args:
            path: Path relative to the base URL.
            params: Query parameters, part of the cache key.
            secret_params: Credentials in the query, kept out of the cache key.
            secret_path: Credential in the path, kept out of the cache key.
            check: Raises when a payload is an error despite an HTTP 200.
            transform: Trims the payload before it is cached.
            ttl: Overrides the adaptive cache lifetime, in seconds. It may depend on
                the answer.
            cache: Set to False for live data.
            not_found: Message of the NotFoundError raised on a 404.
        """

        async def fetch() -> Any:
            data = await self._request(
                f"{self.base_url}{secret_path}{path}",
                {**(secret_params or {}), **(params or {})},
                check,
                not_found,
            )
            return transform(data) if transform else data

        if not cache or not settings.cache_enabled:
            return await fetch()
        return await cached_get(self.service, path, params, fetch, ttl=ttl)

    async def post(
        self,
        path: str,
        body: Any,
        *,
        check: Callable[[Any], None] | None = None,
        cache: bool = False,
    ) -> Any:
        """Read a JSON document that is requested with a POST.

        Not cached by default, as a POST may have an effect. With `cache`, for the APIs
        that are queried this way, the whole body is part of the cache key.
        """

        async def fetch() -> Any:
            return await self._request(f"{self.base_url}{path}", {}, check, None, body)

        if not cache or not settings.cache_enabled:
            return await fetch()
        return await cached_get(self.service, path, {"body": body}, fetch)

    async def get_text(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        transform: Callable[[str], Any] | None = None,
        ttl: float | Callable[[Any], float] | None = None,
        cache: bool = True,
        not_found: str | None = None,
    ) -> Any:
        """GET a text document (CSV, HTML), from the cache when possible."""

        async def fetch() -> Any:
            text = await self._request(
                f"{self.base_url}{path}", params or {}, None, not_found, as_text=True
            )
            return transform(text) if transform else text

        if not cache or not settings.cache_enabled:
            return await fetch()
        return await cached_get(self.service, path, params, fetch, ttl=ttl)

    async def _request(
        self,
        url: str,
        params: dict[str, Any],
        check: Callable[[Any], None] | None,
        not_found: str | None,
        body: Any = None,
        *,
        as_text: bool = False,
    ) -> Any:
        patience = _patience.get() or {}
        if patience.get(self.service, 1) <= 0:
            raise UpstreamUnavailableError(f"{self.label} is not answering")
        deadline = min(clock() + RETRY_BUDGET, _deadline.get())
        for attempt in range(1, MAX_INVITED_ATTEMPTS + 1):
            was_sent = False
            try:
                await self._throttle()
                was_sent = True
                return await self._send(
                    url, params, check, not_found, body, as_text=as_text
                )
            except GrooveError as exc:
                invited = getattr(exc, "retry_after", 0.0)
                delay = invited or 2.0 ** (attempt - 1)
                last = MAX_INVITED_ATTEMPTS if invited else MAX_ATTEMPTS
                too_late = clock() + delay > deadline or not was_sent or has_copy.get()
                if not exc.retryable or attempt >= last or too_late:
                    # With a copy, it was only asked once: this proves nothing.
                    was_asked = (was_sent or attempt > 1) and not has_copy.get()
                    if exc.retryable and was_asked and self.service in patience:
                        patience[self.service] -= 1
                    raise
            await _sleep(delay)
        raise AssertionError("unreachable")

    async def _send(
        self,
        url: str,
        params: dict[str, Any],
        check: Callable[[Any], None] | None,
        not_found: str | None,
        body: Any = None,
        *,
        as_text: bool = False,
    ) -> Any:
        headers = {"User-Agent": settings.http_user_agent or self._user_agent}
        if self._headers:
            headers.update(self._headers())
        limit = _deadline.get()
        if has_copy.get():
            limit = min(limit, clock() + COPY_PATIENCE)
        try:
            async with asyncio.timeout(None if limit == math.inf else limit - clock()):
                resp = await _shared_client().request(
                    "GET" if body is None else "POST",
                    url,
                    params=params or None,
                    json=body,
                    headers=headers,
                    follow_redirects=self._follow_redirects,
                )
        except (TimeoutError, httpx.TimeoutException):
            raise UpstreamUnavailableError(f"{self.label} timed out") from None
        except httpx.TransportError as exc:
            raise UpstreamUnavailableError(
                f"{self.label} is unreachable ({type(exc).__name__})"
            ) from None

        status = resp.status_code
        if status == 404:
            raise NotFoundError(not_found or f"Not found on {self.label}")
        if status in RETRY_STATUSES:
            error = UpstreamUnavailableError(
                f"{self.label} is unavailable or rate limiting (HTTP {status})"
            )
            error.retry_after = _retry_after(resp)
            raise error
        if status in (401, 403):
            raise GrooveError(
                f"{self.label} refused the request (HTTP {status}): "
                "missing or invalid credentials, or access denied"
            )
        if resp.is_redirect:
            raise GrooveError(f"{self.label} redirects are not allowed")
        if resp.is_error:
            raise GrooveError(f"{self.label} returned HTTP {status}{_detail(resp)}")

        if as_text:
            data: Any = resp.text
        elif not resp.content.strip():
            data = None
        else:
            try:
                data = resp.json()
            except ValueError:
                # Usually cut short or replaced by an error page, under heavy load.
                raise UpstreamUnavailableError(
                    f"{self.label} returned invalid JSON"
                ) from None
        if check:
            check(data)
        return data

    async def _throttle(self) -> None:
        """Reserve the next request slot. Atomic: no await before the update."""
        now = clock()
        slot = max(now, self._next_slot) if self.min_interval else now
        if slot >= _deadline.get():
            raise UpstreamUnavailableError(f"No time left to ask {self.label}")
        self._next_slot = slot + self.min_interval
        if slot > now:
            await _sleep(slot - now)


def _retry_after(resp: httpx.Response) -> float:
    try:
        seconds = float(resp.headers.get("Retry-After", 0))
    except ValueError:
        return 0.0
    return min(max(seconds, 0.0), MAX_RETRY_AFTER)


def _detail(resp: httpx.Response) -> str:
    """Short error message from a JSON error body, if there is one."""
    try:
        body = resp.json()
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    message = body.get("error") or body.get("message")
    return f": {message[:200]}" if isinstance(message, str) else ""
