"""Tests for the import links of Soundiiz."""

import json

import pytest

from groove_mcp.errors import GrooveError, UpstreamUnavailableError
from groove_mcp.soundiiz import create_import_links

URL = "https://soundiiz.com/go/import-playlist"
SONG = {"title": "Get Lucky", "artists": ["Daft Punk"], "isrc": "USQX91300108"}


def link(number=1):
    return {"status": "success", "nbTracks": 1, "shareUrl": f"{URL}/{number}"}


def refusal(message):
    return {"status": "error", "message": message}


def bodies(api):
    return [json.loads(request.content) for request in api.requests]


async def test_a_link_for_a_service(api):
    api.add(URL, link())

    assert await create_import_links("Mix", [SONG], "Deezer") == [f"{URL}/1"]

    assert bodies(api) == [
        {"title": "Mix", "tracklist": [SONG], "destination": "deezer"}
    ]


@pytest.mark.parametrize(
    ("service", "destination"),
    [
        ("Apple Music", "applemusicapp"),
        ("youtube-music", "ytmusic"),
        ("YouTube", "youtube"),
        ("Amazon Music", "amazonmusic"),
        ("TIDAL", "tidal"),
    ],
)
async def test_services_are_known_by_their_usual_names(api, service, destination):
    api.add(URL, link())

    await create_import_links("Mix", [SONG], service)

    assert bodies(api)[0]["destination"] == destination


async def test_the_user_chooses_when_the_service_is_unknown(api):
    api.add(URL, refusal("Unsupported playlist destination 'foo'."), status=400)
    api.add(URL, link())

    assert await create_import_links("Mix", [SONG], "foo") == [f"{URL}/1"]

    assert "destination" not in bodies(api)[1]


async def test_long_playlists_have_several_links(api):
    for number in (1, 2, 3):
        api.add(URL, link(number))

    links = await create_import_links("Mix", [SONG] * 401, "deezer")

    assert links == [f"{URL}/1", f"{URL}/2", f"{URL}/3"]
    assert [b["title"] for b in bodies(api)] == ["Mix (1/3)", "Mix (2/3)", "Mix (3/3)"]
    assert [len(b["tracklist"]) for b in bodies(api)] == [200, 200, 1]


async def test_the_reason_of_a_refusal_is_given(api):
    api.add(URL, refusal("Missing playlist 'title' field."), status=400)

    with pytest.raises(GrooveError, match="Missing playlist 'title' field"):
        await create_import_links("", [SONG])


async def test_a_failure_is_not_taken_for_an_unknown_service(api):
    api.add(URL, status=503)

    with pytest.raises(UpstreamUnavailableError, match="Soundiiz is unavailable"):
        await create_import_links("Mix", [SONG], "deezer")

    assert all("destination" in body for body in bodies(api))


@pytest.mark.parametrize("answer", [{}, [], {"shareUrl": "https://example.com/x"}])
async def test_an_unexpected_answer_is_not_a_link(api, answer):
    api.add(URL, answer)

    with pytest.raises(GrooveError, match="without a link"):
        await create_import_links("Mix", [SONG])
