"""Errors whose message is safe and useful to show to the MCP client.

Messages must never contain a request URL: some APIs carry their key in it.
"""

from collections.abc import Iterable

MAX_SUGGESTIONS = 3


class GrooveError(RuntimeError):
    """An anticipated failure, reported to the model as is."""

    retryable = False


class NotFoundError(GrooveError):
    """The requested item does not exist upstream, but others look like it."""

    def __init__(self, message: str, suggestions: Iterable[str] = ()) -> None:
        self.reason = message
        self.suggestions = list(dict.fromkeys(suggestions))[:MAX_SUGGESTIONS]
        if self.suggestions:
            message += f". Did you mean: {'; '.join(self.suggestions)}?"
        super().__init__(message)


class ConfigurationError(GrooveError, ValueError):
    """A credential or setting is missing."""


class UpstreamUnavailableError(GrooveError):
    """The API is unreachable, overloaded or rate limiting us."""

    retryable = True
