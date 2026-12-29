"""Errors whose message is safe and useful to show to the MCP client.

Messages must never contain a request URL: some APIs carry their key in it.
"""

from collections.abc import Iterable

MAX_SUGGESTIONS = 3


class GrooveError(RuntimeError):
    """An anticipated failure, reported to the model as is."""

    retryable = False


class NotFoundError(GrooveError):
    """The requested item does not exist upstream, but others look like it.

    `songs` are those of the artist asked for, when no other suggestion is convincing.
    """

    def __init__(
        self, message: str, suggestions: Iterable[str] = (), songs: Iterable[str] = ()
    ) -> None:
        self.reason = message
        self.suggestions = list(dict.fromkeys(suggestions))[:MAX_SUGGESTIONS]
        self.songs = list(dict.fromkeys(songs))
        if self.suggestions:
            message += f". Did you mean: {'; '.join(self.suggestions)}?"
        if self.songs:
            message += f". Songs of this artist: {'; '.join(self.songs)}"
        super().__init__(message)


class ConfigurationError(GrooveError, ValueError):
    """A credential or setting is missing."""


class UpstreamUnavailableError(GrooveError):
    """The API is unreachable, overloaded or rate limiting us."""

    retryable = True
