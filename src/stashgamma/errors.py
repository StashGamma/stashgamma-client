"""Exceptions raised by the StashGamma client. All derive from StashGammaError."""
from __future__ import annotations


class StashGammaError(Exception):
    """Base class: catch this to handle anything the client can raise."""


class BadRequestError(StashGammaError):
    """HTTP 400: malformed or inverted date range, or an unknown interval."""


class AuthError(StashGammaError):
    """HTTP 401: missing, invalid, expired or revoked API key."""


class NotFoundError(StashGammaError):
    """HTTP 404: no EOD data for that symbol (or no dividend history for adjusted=true)."""


class RateLimitError(StashGammaError):
    """HTTP 429: a plan window (hour, day or week) is used up.

    `retry_after` is the server's Retry-After in seconds. The client only sleeps and retries
    when that wait is short (see StashGammaClient.max_wait); otherwise it raises this at once.
    """

    def __init__(self, message: str, retry_after: int | None = None, headers: dict | None = None):
        super().__init__(message)
        self.retry_after = retry_after
        self.headers = headers or {}


class ServerError(StashGammaError):
    """HTTP 5xx or an unexpected response."""


class McpError(StashGammaError):
    """A JSON-RPC protocol error from the MCP endpoint (bad method, bad params, ...)."""


class McpToolError(StashGammaError):
    """The tool ran and reported `isError: true` (rate limited, bad symbol, no data, ...)."""


class WriteToolBlocked(StashGammaError):
    """call_tool refused a tool that is not marked read-only.

    The MCP server exposes tools that change your StashGamma portfolio. This client blocks them
    unless you pass allow_writes=True.
    """
