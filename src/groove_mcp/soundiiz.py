"""Soundiiz: links that import a playlist into a streaming account.

The API is public and needs no key. It takes a list of tracks and returns a page, valid
for 24 hours, where the user signs in to a streaming service and confirms the import.
See https://soundiiz.com/api/doc/public_import
"""

import re

from .errors import GrooveError, UpstreamUnavailableError
from .http import ApiClient

MAX_TRACKS = 200  # in a link

# Services whose identifier is not their name, without its spaces.
_SERVICES = {"applemusic": "applemusicapp", "youtubemusic": "ytmusic"}

_api = ApiClient("soundiiz", "Soundiiz", "https://soundiiz.com", min_interval=1.0)


async def create_import_links(
    title: str, tracks: list[dict], service: str = ""
) -> list[str]:
    """Send a playlist to Soundiiz, with a link for every 200 tracks.

    Args:
        title: Name of the playlist.
        tracks: Tracks with a `title`, `artists`, and if known an `album` and `isrc`.
        service: Name of the streaming service. The user chooses it on the page when it
            is empty, or unknown to Soundiiz.
    """
    destination = re.sub(r"[\W_]+", "", service.lower())
    destination = _SERVICES.get(destination, destination)
    parts = [tracks[i : i + MAX_TRACKS] for i in range(0, len(tracks), MAX_TRACKS)]
    links = []
    for number, part in enumerate(parts, 1):
        body = {
            "title": f"{title} ({number}/{len(parts)})" if len(parts) > 1 else title,
            "tracklist": part,
        }
        links.append(await _create_link(body, destination))
    return links


async def _create_link(body: dict, destination: str) -> str:
    if destination:
        try:
            return await _post({**body, "destination": destination})
        except UpstreamUnavailableError:
            raise
        except GrooveError:
            pass  # most likely an unknown service: the user will choose
    return await _post(body)


async def _post(body: dict) -> str:
    answer = await _api.post("/go/import-playlist", body)
    link = answer.get("shareUrl") if isinstance(answer, dict) else None
    if not isinstance(link, str) or not link.startswith("https://soundiiz.com/"):
        raise GrooveError("Soundiiz answered without a link")
    return link
