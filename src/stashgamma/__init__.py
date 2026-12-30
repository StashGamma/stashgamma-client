"""StashGamma client: REST, MCP, and an offline 1099-B preflight, plus a local demo server."""
from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import dataclass

from .client import EodResult, StashGammaClient, mask_key
from .demo_server import DEMO_KEY, DemoServer
from .errors import (
    AuthError,
    BadRequestError,
    McpError,
    McpToolError,
    NotFoundError,
    RateLimitError,
    ServerError,
    StashGammaError,
    WriteToolBlocked,
)
from .mcp import McpClient

__version__ = "0.1.0"

__all__ = [
    "AuthError",
    "BadRequestError",
    "DemoServer",
    "EodResult",
    "McpClient",
    "McpError",
    "McpToolError",
    "NotFoundError",
    "RateLimitError",
    "ServerError",
    "Session",
    "StashGammaClient",
    "StashGammaError",
    "WriteToolBlocked",
    "mask_key",
    "session",
]


@dataclass
class Session:
    rest: StashGammaClient
    mcp: McpClient
    demo: bool

    @property
    def mode(self) -> str:
        return "DEMO (local server, synthetic data)" if self.demo else "LIVE (www.stashgamma.com)"


@contextmanager
def session(force_demo: bool = False):
    """Yield a Session wired to the live service when STASHGAMMA_API_KEY is set, else to a local demo server.

    This is what every script in examples/ uses, so each one runs with no key and no network.
    Set STASHGAMMA_DEMO=1 (or pass force_demo=True) to use the demo server even when a key is set.
    """
    key = os.environ.get("STASHGAMMA_API_KEY")
    if key and not force_demo and os.environ.get("STASHGAMMA_DEMO") != "1":
        yield Session(StashGammaClient(key), McpClient(key), demo=False)
        return
    with DemoServer() as srv:
        yield Session(
            StashGammaClient(srv.api_key, base_url=srv.base_url),
            McpClient(srv.api_key, url=srv.mcp_url),
            demo=True,
        )
