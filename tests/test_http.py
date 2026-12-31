"""Tests for the shared HTTP layer."""

import asyncio

import httpx
import pytest

from groove_mcp.cache import collect_stale_notes, get_cache
from groove_mcp.config import settings
from groove_mcp.errors import GrooveError, NotFoundError, UpstreamUnavailableError
from groove_mcp.http import (
    MAX_ATTEMPTS,
    MAX_INVITED_ATTEMPTS,
    ApiClient,
    give_up,
    give_up_after,
    time_limit,
)

URL = "https://api.example/item"


@pytest.fixture
def client():
    return ApiClient("test", "Example", "https://api.example")


async def test_second_call_is_served_from_the_cache(api, client):
    api.add(URL, {"a": 1})

    assert await client.get("/item", {"q": "x"}) == {"a": 1}
    assert await client.get("/item", {"q": "x"}) == {"a": 1}
    assert len(api.requests) == 1


async def test_live_data_is_never_cached(api, client):
    api.add(URL, {"a": 1})
    api.add(URL, {"a": 2})

    assert await client.get("/item", cache=False) == {"a": 1}
    assert await client.get("/item", cache=False) == {"a": 2}


async def test_cache_can_be_disabled(api, client, monkeypatch):
    monkeypatch.setattr(settings, "cache_enabled", False)
    api.add(URL, {"a": 1})

    await client.get("/item")
    await client.get("/item")

    assert len(api.requests) == 2


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_transient_statuses_are_retried(api, client, status):
    api.add(URL, status=status)
    api.add(URL, {"a": 1})

    assert await client.get("/item") == {"a": 1}
    assert api.sleeps == [1.0]


async def test_timeouts_are_retried_then_reported(api, client):
    api.add(URL, error=httpx.ConnectTimeout("boom"))

    with pytest.raises(UpstreamUnavailableError, match="Example timed out"):
        await client.get("/item")
    assert len(api.requests) == MAX_ATTEMPTS
    assert api.sleeps == [1.0, 2.0, 4.0]


async def test_retries_stop_when_the_time_is_up(api, client, monkeypatch):
    monkeypatch.setattr("groove_mcp.http.RETRY_BUDGET", 0.5)
    api.add(URL, status=503)

    with pytest.raises(UpstreamUnavailableError):
        await client.get("/item")
    assert len(api.requests) == 1


async def test_a_service_that_does_not_answer_is_given_up(api, client):
    api.add(f"{URL}/1", status=503)
    api.add(f"{URL}/2", {"a": 2})

    with give_up_after("test", 1):
        with pytest.raises(UpstreamUnavailableError, match="HTTP 503"):
            await client.get("/item/1")
        with pytest.raises(UpstreamUnavailableError, match="is not answering"):
            await client.get("/item/2")
        assert len(api.requests) == MAX_ATTEMPTS  # the second one was not sent
    assert await client.get("/item/2") == {"a": 2}


async def test_a_request_that_was_not_sent_is_not_a_failure(api, client):
    api.add(URL, {"a": 1})

    with give_up_after("test", 1):
        with time_limit(0), pytest.raises(UpstreamUnavailableError, match="No time"):
            await client.get("/item")
        assert await client.get("/item") == {"a": 1}
        give_up("test")
        with pytest.raises(UpstreamUnavailableError, match="is not answering"):
            await client.get("/item", {"q": "other"})


async def test_only_failures_make_give_up_a_service(api, client):
    """Neither what does not exist, nor another service, nor an expired copy."""
    api.add(f"{URL}/1", status=404)
    api.add(f"{URL}/2", {"a": 2})
    api.add(f"{URL}/3", {"a": 3})
    api.add(f"{URL}/3", status=503)
    await client.get("/item/3", ttl=0)

    with give_up_after("other", 0), give_up_after("test", 1):
        with pytest.raises(NotFoundError):
            await client.get("/item/1")
        assert await client.get("/item/3", ttl=0) == {"a": 3}
        assert await client.get("/item/2") == {"a": 2}


async def test_a_time_limit_keeps_what_was_answered(api, client):
    api.add(URL, {"a": 1})
    api.add("https://api.example/other", {"b": 2})
    api.seconds[URL] = 6

    with time_limit(5):
        assert await client.get("/item") == {"a": 1}
        with pytest.raises(UpstreamUnavailableError, match="No time left"):
            await client.get("/other")
        assert await client.get("/item") == {"a": 1}  # from the cache

    assert await client.get("/other") == {"b": 2}
    assert len(api.requests) == 2


async def test_a_time_limit_does_not_wait_for_a_slot_or_a_retry(api):
    client = ApiClient("test", "Example", "https://api.example", min_interval=20)
    api.add(URL, status=503, headers={"Retry-After": "8"})

    with time_limit(5), time_limit(60):  # the shortest one applies
        for _ in range(2):
            with pytest.raises(UpstreamUnavailableError):
                await client.get("/item")

    assert len(api.requests) == 1
    assert api.sleeps == []


async def test_a_time_limit_stops_a_request_that_lasts(monkeypatch, client):
    async def answer(_):
        await asyncio.sleep(5)

    monkeypatch.setattr(
        "groove_mcp.http._build_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(answer)),
    )

    with time_limit(0.05):
        with pytest.raises(UpstreamUnavailableError, match="Example timed out"):
            await client.get("/item")


@pytest.mark.parametrize(
    ("header", "delay"), [("4", 4.0), ("3600", 10.0), ("Wed, 21 Oct", 1.0)]
)
async def test_retry_after_is_honored_within_reason(api, client, header, delay):
    api.add(URL, status=429, headers={"Retry-After": header})
    api.add(URL, {})

    await client.get("/item")

    assert api.sleeps == [delay]


async def test_more_attempts_when_the_server_says_when_to_come_back(api, client):
    for _ in range(MAX_INVITED_ATTEMPTS - 1):
        api.add(URL, status=503, headers={"Retry-After": "1"})
    api.add(URL, {"ok": True})

    assert await client.get("/item") == {"ok": True}
    assert api.sleeps == [1.0] * (MAX_INVITED_ATTEMPTS - 1)


async def test_attempts_are_limited_even_so(api, client):
    api.add(URL, status=503, headers={"Retry-After": "1"})

    with pytest.raises(UpstreamUnavailableError):
        await client.get("/item")
    assert len(api.requests) == MAX_INVITED_ATTEMPTS


async def test_not_found_is_not_retried(api, client):
    api.add(URL, status=404)

    with pytest.raises(NotFoundError, match="No such item"):
        await client.get("/item", not_found="No such item")
    assert len(api.requests) == 1


async def test_client_errors_carry_the_reason_given_by_the_api(api, client):
    api.add(URL, {"error": "range is invalid"}, status=400)

    with pytest.raises(GrooveError, match="HTTP 400: range is invalid"):
        await client.get("/item")


async def test_invalid_json_is_reported(api, client):
    api.add(URL, content=b"<html>")

    with pytest.raises(GrooveError, match="invalid JSON"):
        await client.get("/item")


async def test_empty_body_is_none(api, client):
    api.add(URL, content=b"")

    assert await client.get("/item") is None


@pytest.mark.parametrize("status", [400, 401, 403, 404, 503])
async def test_secrets_never_leak(api, client, caplog, status):
    caplog.set_level("DEBUG")
    api.add("https://api.example/KEY/item", status=status)

    with pytest.raises(GrooveError) as exc_info:
        await client.get(
            "/item", secret_path="/KEY", secret_params={"api_key": "SECRET"}
        )

    messages = " ".join(r.getMessage() for r in caplog.records if r.name != "httpcore")
    for secret in ("KEY", "SECRET"):
        assert secret not in str(exc_info.value)
        assert secret not in messages
    # The original exception holds the URL, and could end up in a traceback.
    assert exc_info.value.__cause__ is None


async def test_secrets_are_not_part_of_the_cache_key(api, client):
    api.add(URL, {"a": 1})

    await client.get("/item", secret_params={"api_key": "old"})
    await client.get("/item", secret_params={"api_key": "new"})

    assert len(api.requests) == 1


async def test_requests_are_spaced(api):
    client = ApiClient("test", "Example", "https://api.example", min_interval=5)
    api.add(URL, {})

    for _ in range(3):
        await client.get("/item", cache=False)

    assert api.sleeps == [pytest.approx(5, abs=0.5), pytest.approx(10, abs=0.5)]


async def test_expired_data_is_served_when_the_api_is_down(api, client):
    get_cache().set("test", "/item", {"a": 1}, ttl=-10)
    api.add(URL, status=503)

    with collect_stale_notes() as notes:
        assert await client.get("/item") == {"a": 1}

    assert len(notes) == 1
    assert "may be outdated" in notes[0]


async def test_a_saturated_service_is_asked_once_when_there_is_a_copy(api, client):
    get_cache().set("test", "/item", {"a": 1}, ttl=-10)
    api.add(URL, status=503, headers={"Retry-After": "3"})

    assert await client.get("/item") == {"a": 1}

    assert len(api.requests) == 1
    assert api.sleeps == []


async def test_a_slow_service_is_not_awaited_when_there_is_a_copy(monkeypatch, client):
    async def answer(_):
        await asyncio.sleep(5)

    monkeypatch.setattr(
        "groove_mcp.http._build_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(answer)),
    )
    monkeypatch.setattr("groove_mcp.http.COPY_PATIENCE", 0.05)
    get_cache().set("test", "/item", {"a": 1}, ttl=-10)

    assert await client.get("/item") == {"a": 1}


async def test_expired_data_does_not_hide_a_real_error(api, client):
    get_cache().set("test", "/item", {"a": 1}, ttl=-10)
    api.add(URL, status=404)

    with pytest.raises(NotFoundError):
        await client.get("/item")


async def test_expired_data_is_refreshed(api, client):
    get_cache().set("test", "/item", {"a": 1}, ttl=-10)
    api.add(URL, {"a": 2})

    assert await client.get("/item") == {"a": 2}
    assert get_cache().get("test", "/item") == {"a": 2}


async def test_user_agent(api, client, monkeypatch):
    api.add(URL, {})
    await client.get("/item", cache=False)
    monkeypatch.setattr(settings, "http_user_agent", "custom/1.0")
    await client.get("/item", cache=False)

    agents = [r.headers["User-Agent"] for r in api.requests]
    assert agents == ["music-metadata-mcp/1.0", "custom/1.0"]


async def test_a_truncated_answer_is_requested_again(api, client):
    api.add(URL, content=b'{"id": 1, "na')
    api.add(URL, {"id": 1})

    assert await client.get("/item") == {"id": 1}
    assert len(api.requests) == 2


async def test_a_post_is_only_cached_on_request(api, client):
    api.add("https://api.example/x", {"n": 1})

    for _ in range(2):
        await client.post("/x", {"q": "a"})
    assert len(api.requests) == 2

    for _ in range(2):
        await client.post("/x", {"q": "a"}, cache=True)
    assert len(api.requests) == 3
    await client.post("/x", {"q": "b"}, cache=True)  # the body is part of the key
    assert len(api.requests) == 4
