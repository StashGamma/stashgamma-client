"""Minimal MCP client for the StashGamma endpoint (Streamable HTTP, stateless, JSON responses).

The server needs no session: every call is one JSON-RPC POST. This file shows the raw protocol so you
can see exactly what an agent sends. To use the official SDK instead, see docs/mcp.md.

    from stashgamma import McpClient
    mcp = McpClient()                      # reads STASHGAMMA_API_KEY
    print([t["name"] for t in mcp.list_tools(read_only=True)])
    data = mcp.call_tool("get_eod_data", {"symbol": "QQQ", "interval": "weekly"})

Safety: tools that change your StashGamma portfolio (add/import/remove/clear) are refused unless you pass
allow_writes=True. The server marks them with annotations.readOnlyHint=false, and so does this check.
The API key goes in the X-Api-Key header, never in the URL (URL keys end up in logs and proxies).
"""
from __future__ import annotations

import itertools
import json
import os
from typing import Any

import requests

from .client import check_endpoint, mask_key
from .errors import McpError, McpToolError, ServerError, WriteToolBlocked, AuthError

DEFAULT_MCP_URL = "https://www.stashgamma.com/api/dataapi/mcp"
PROTOCOL_VERSION = "2025-03-26"


class McpClient:
    def __init__(
        self,
        api_key: str | None = None,
        url: str | None = None,
        timeout: float = 20.0,
        allow_writes: bool = False,
        session: requests.Session | None = None,
        allow_custom_host: bool = False,
    ):
        self.api_key = api_key or os.environ.get("STASHGAMMA_API_KEY")
        self.url = url or os.environ.get("STASHGAMMA_MCP_URL") or DEFAULT_MCP_URL
        self.timeout = timeout
        self.allow_writes = allow_writes
        self.allow_custom_host = allow_custom_host
        self.server_info: dict[str, Any] = {}
        self.instructions: str = ""
        self.demo = False
        self._session = session or requests.Session()
        self._ids = itertools.count(1)
        self._tools: list[dict[str, Any]] | None = None

    def __repr__(self) -> str:
        return f"McpClient(url={self.url!r}, api_key={mask_key(self.api_key)!r}, allow_writes={self.allow_writes})"

    # ------------------------------------------------------------ protocol calls
    def initialize(self) -> dict[str, Any]:
        """Handshake. Works without a key. Fills server_info and instructions."""
        result = self._rpc(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "stashgamma-client", "version": "0.1.0"},
            },
        )
        self.server_info = result.get("serverInfo", {})
        self.instructions = result.get("instructions", "")
        self._notify("notifications/initialized")
        return result

    def list_tools(self, read_only: bool = False, refresh: bool = False) -> list[dict[str, Any]]:
        """Tool definitions (name, description, inputSchema, annotations). Works without a key.

        read_only=True keeps only tools the server marks readOnlyHint=true.
        """
        if self._tools is None or refresh:
            self._tools = self._rpc("tools/list", {}).get("tools", [])
        if read_only:
            return [t for t in self._tools if is_read_only(t)]
        return list(self._tools)

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None, allow_writes: bool | None = None) -> Any:
        """Call one tool and return its parsed JSON (or the raw text if it is not JSON).

        Raises McpToolError when the tool reports isError (rate limit, bad symbol, no data, ...) and
        WriteToolBlocked for a tool that is not read-only unless allow_writes is on.
        """
        if not self.api_key:
            raise AuthError("No API key. Set STASHGAMMA_API_KEY (tool calls need one; discovery does not).")
        permitted = self.allow_writes if allow_writes is None else allow_writes
        if not permitted:
            tool = next((t for t in self.list_tools() if t.get("name") == name), None)
            if tool is None:
                raise McpError(f"Unknown tool {name!r}. Known: {', '.join(t['name'] for t in self.list_tools())}")
            if not is_read_only(tool):
                raise WriteToolBlocked(
                    f"{name} changes your StashGamma portfolio and is blocked by default. "
                    "Pass allow_writes=True if you really mean it."
                )
        result = self._rpc("tools/call", {"name": name, "arguments": arguments or {}})
        text = "".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
        if result.get("isError"):
            raise McpToolError(text or "tool reported an error")
        try:
            return json.loads(text)
        except ValueError:
            return text

    def usage(self) -> dict[str, Any]:
        """get_api_usage: plan, used, limits and remaining per window. Does not count against your quota."""
        return self.call_tool("get_api_usage")

    # ------------------------------------------------------------------ transport
    def _headers(self) -> dict[str, str]:
        h = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "stashgamma-client/0.1",
        }
        if self.api_key:
            h["X-Api-Key"] = self.api_key
        return h

    def _post(self, payload: dict[str, Any]) -> requests.Response:
        check_endpoint(self.url, self.api_key, self.allow_custom_host)
        try:
            resp = self._session.post(self.url, json=payload, headers=self._headers(), timeout=self.timeout, allow_redirects=False)
        except requests.RequestException as exc:
            raise ServerError(f"Network error calling {self.url}: {exc.__class__.__name__}") from exc
        if 300 <= resp.status_code < 400:
            raise ServerError(f"Unexpected redirect (HTTP {resp.status_code}); not following it, to keep the API key on {self.url}")
        self.demo = self.demo or resp.headers.get("X-StashGamma-Demo") == "synthetic"
        return resp

    def _rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        resp = self._post({"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params})
        if resp.status_code == 401:
            raise AuthError("Missing, invalid or revoked API key.")
        if not resp.ok:
            raise ServerError(f"HTTP {resp.status_code} from the MCP endpoint")
        body = _parse_body(resp)
        if "error" in body:
            err = body["error"]
            raise McpError(f"{err.get('message', 'MCP error')} (code {err.get('code')})")
        return body.get("result", {})

    def _notify(self, method: str) -> None:
        try:
            self._post({"jsonrpc": "2.0", "method": method})
        except ServerError:
            pass  # a stateless server may ignore notifications; never fail the handshake over one



def is_read_only(tool: dict[str, Any]) -> bool:
    return (tool.get("annotations") or {}).get("readOnlyHint") is True


def _parse_body(resp: requests.Response) -> dict[str, Any]:
    """The server answers application/json; accept a one-event text/event-stream too."""
    ctype = resp.headers.get("Content-Type", "")
    text = resp.text
    if "text/event-stream" in ctype:
        for line in text.splitlines():
            if line.startswith("data:"):
                text = line[5:].strip()
                break
    try:
        return json.loads(text)
    except ValueError as exc:
        raise ServerError("The MCP endpoint did not return JSON") from exc
