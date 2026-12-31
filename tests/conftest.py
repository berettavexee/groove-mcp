"""Shared fixtures: no test may touch the network or the real cache."""

import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from groove_mcp import cache, http, itunes
from groove_mcp.config import settings

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> Any:
    """Load a response recorded from the real API."""
    return json.loads((FIXTURES / f"{name}.json").read_text())


class FakeApi:
    """Stands for the network: answers registered URLs, and fails on others."""

    def __init__(self) -> None:
        self._routes: dict[str, list[httpx.Response | Exception]] = {}
        self.requests: list[httpx.Request] = []
        self.sleeps: list[float] = []
        self.seconds: dict[str, float] = {}  # that a request to a URL seems to take
        self.elapsed = 0.0

    def add(
        self,
        url: str,
        payload: Any = None,
        *,
        status: int = 200,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
        error: Exception | None = None,
    ) -> None:
        """Register a reply. Several replies to a URL are used in turn."""
        reply = error or httpx.Response(
            status,
            headers=headers,
            content=json.dumps(payload).encode() if content is None else content,
        )
        self._routes.setdefault(url, []).append(reply)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url.copy_with(query=None))
        self.elapsed += self.seconds.get(url, 0)
        replies = self._routes.get(url) or self._routes.get("*")
        assert replies, f"Unexpected request: {request.url}"
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, Exception):
            raise reply
        return httpx.Response(
            reply.status_code, headers=reply.headers, content=reply.content
        )

    def params(self, index: int = -1) -> dict[str, str]:
        return dict(self.requests[index].url.params)

    def urls(self) -> list[str]:
        return [str(r.url.copy_with(query=None)) for r in self.requests]

    def assert_called_once_with(self, url: str, params: dict | None = None) -> None:
        assert self.urls() == [url]
        assert self.params() == {k: str(v) for k, v in (params or {}).items()}

    def assert_not_called(self) -> None:
        assert self.requests == []


@pytest.fixture(autouse=True)
def api(monkeypatch, tmp_path) -> FakeApi:
    fake = FakeApi()
    # Unless a test says otherwise, MusicBrainz knows no page of Deezer.
    fake.add("https://musicbrainz.org/ws/2/url", status=404)

    async def sleep(seconds: float) -> None:
        fake.sleeps.append(seconds)

    monkeypatch.setattr(
        http,
        "_build_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake)),
    )
    monkeypatch.setattr(http, "_sleep", sleep)
    monkeypatch.setattr(http, "clock", lambda: time.monotonic() + fake.elapsed)
    # Pauses are not real: the slots reserved by other tests would be far ahead.
    for name, module in list(sys.modules.items()):
        if name.startswith("groove_mcp."):
            for value in vars(module).values():
                if isinstance(value, http.ApiClient):
                    value._next_slot = 0.0

    # Neither the environment nor a .env file may influence the tests.
    for name, value in {
        "cache_db_path": str(tmp_path / "cache.db"),
        "cache_enabled": True,
        "lastfm_api_key": "",
        "listenbrainz_token": "",
        "genius_access_token": "",
        "theaudiodb_api_key": "",
        "fanarttv_api_key": "",
        "discogs_token": "",
        "groove_services": "",
        "deezer_raw_output": False,
        "http_user_agent": "",
        "playlist_dir": str(tmp_path / "playlists"),
    }.items():
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(cache, "_cache", None)
    itunes._year_requests.clear()
    return fake
