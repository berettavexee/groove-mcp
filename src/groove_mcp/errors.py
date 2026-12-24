"""Errors whose message is safe and useful to show to the MCP client.

Messages must never contain a request URL: some APIs carry their key in it.
"""


class GrooveError(RuntimeError):
    """An anticipated failure, reported to the model as is."""

    retryable = False


class NotFoundError(GrooveError):
    """The requested item does not exist upstream."""


class ConfigurationError(GrooveError, ValueError):
    """A credential or setting is missing."""


class UpstreamUnavailableError(GrooveError):
    """The API is unreachable, overloaded or rate limiting us."""

    retryable = True
