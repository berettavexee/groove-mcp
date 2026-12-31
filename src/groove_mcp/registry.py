"""Tool registration: output format, error reporting and tool groups."""

import functools
import inspect
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import ValidationError

from . import __version__
from .cache import collect_stale_notes
from .config import Settings
from .errors import GrooveError
from .http import close_client
from .output import to_json

logger = logging.getLogger(__name__)

# Groups that are useless without a credential, and the setting holding it.
REQUIRED_KEYS = {
    "lastfm": "lastfm_api_key",
    "genius": "genius_access_token",
    "fanarttv": "fanarttv_api_key",
    "discogs": "discogs_token",
}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    group: str
    fn: Callable[..., Awaitable[Any]]
    annotations: ToolAnnotations


REGISTRY: list[ToolSpec] = []


def tool(
    *, read_only: bool = True, destructive: bool = False, local: bool = False
) -> Callable:
    """Register a tool, whose group is the first word of its name.

    The function returns plain data; the tool returns it as JSON. Anticipated
    errors reach the model with their message, which the SDK would hide otherwise.
    """

    def decorator(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            with collect_stale_notes() as notes:
                try:
                    text = to_json(await fn(*args, **kwargs))
                except (ValidationError, KeyError, TypeError) as exc:
                    logger.exception("Unexpected data in %s", fn.__name__)
                    raise ToolError(
                        "The API answered in an unexpected format"
                        f" ({type(exc).__name__}); it may have changed"
                    ) from exc
                except (GrooveError, ValueError) as exc:
                    raise ToolError(str(exc)) from exc
            return [text, *(f"Warning: {note}" for note in notes)] if notes else text

        REGISTRY.append(
            ToolSpec(
                name=fn.__name__,
                group=fn.__name__.partition("_")[0],
                fn=wrapper,
                annotations=ToolAnnotations(
                    read_only_hint=read_only,
                    destructive_hint=None if read_only else destructive,
                    # The other tools write a new file each time.
                    idempotent_hint=read_only or destructive,
                    open_world_hint=not local,
                ),
            )
        )
        return wrapper

    return decorator


def enabled_groups(groups: Iterable[str], settings: Settings) -> set[str]:
    """Groups to expose: those in GROOVE_SERVICES, else all the usable ones."""
    groups = set(groups)
    requested = {
        name.strip().lower()
        for name in settings.groove_services.split(",")
        if name.strip()
    }
    if unknown := requested - groups:
        logger.warning(
            "Unknown names in GROOVE_SERVICES: %s (available: %s)",
            ", ".join(sorted(unknown)),
            ", ".join(sorted(groups)),
        )
    if requested & groups:
        return requested & groups
    return {
        group
        for group in groups
        if group not in REQUIRED_KEYS or getattr(settings, REQUIRED_KEYS[group])
    }


@asynccontextmanager
async def _lifespan(_: MCPServer) -> AsyncIterator[None]:
    try:
        yield
    finally:
        await close_client()


def build_server(settings: Settings, instructions: dict[str, str]) -> MCPServer:
    """Create a server exposing the registered tools of the enabled groups.

    `instructions` has a text for each group that needs one.
    """
    groups = enabled_groups({spec.group for spec in REGISTRY}, settings)
    useful = [text for group, text in instructions.items() if group in groups]
    server = MCPServer(
        "groove-mcp",
        version=__version__,
        instructions="\n".join(["Music metadata from several catalogs.", *useful]),
        lifespan=_lifespan,
    )
    for spec in REGISTRY:
        if spec.group in groups:
            server.add_tool(
                spec.fn,
                name=spec.name,
                description=inspect.getdoc(spec.fn),
                annotations=spec.annotations,
                # Text only: a structured copy would double the response.
                structured_output=False,
            )
    return server
