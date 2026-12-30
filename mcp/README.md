# StashGamma MCP

Endpoint: `https://www.stashgamma.com/api/dataapi/mcp`
Transport: Streamable HTTP, stateless, plain JSON responses (no SSE, no session to keep alive).
Auth: your Data API key in the **`X-Api-Key` header**. Same key and same hour/day/week quota as REST.

`initialize`, `tools/list` and `ping` work **without a key**. Tool calls need one.

> **Keep the key out of the URL.** The service also accepts `/dataapi/mcp/{key}` and `?key=`, but URLs end up in logs, proxies and shell history. Use the header.

## The tool menu (captured from the live server, 2026-12-29)

`python -m stashgamma mcp tools --live` prints the current list. The snapshot is in [`src/stashgamma/data/`](../src/stashgamma/data/mcp-tools-live-2026-12-29.json).

| Tool | Read-only | Notes |
|---|---|---|
| `get_eod_data` | yes | `symbol`, `from`, `to`, `interval`, `adjusted`. Counts as one request |
| `get_latest_quote` | yes | latest EOD bar plus change vs the previous close. One request |
| `get_api_usage` | yes | plan, used, limits, remaining. **Free**: not counted |
| `analyze_options_trade` | yes | QQQ options trade (1–4 legs, one expiration) analysis |
| `get_options_trade_menu` | yes | expirations and strikes available |
| `get_portfolio_positions` | yes | positions saved in the account that owns the key |
| `add_portfolio_position` | **no** | adds or updates a position |
| `import_portfolio_csv` | **no, destructive** | bulk load from CSV text (`mode` can replace) |
| `remove_portfolio_position` | **no, destructive** | deletes one position |
| `clear_portfolio` | **no, destructive** | deletes every position in the named portfolio |

The four write tools change your **StashGamma portfolio list**. They are not broker orders; StashGamma's broker connections are read-only. Even so, give an agent only the tools you want it to have.

## Connect a chat client

Replace `YOUR_API_KEY`, or better, export `STASHGAMMA_API_KEY` where the client supports expansion.

| Client | Config | Notes |
|---|---|---|
| Claude Desktop | [`claude_desktop_config.json`](claude_desktop_config.json) | The `url` + `headers` form StashGamma documents. Restart the app afterwards |
| Claude Code | `claude mcp add --transport http stashgamma https://www.stashgamma.com/api/dataapi/mcp --header "X-Api-Key: $STASHGAMMA_API_KEY"` or commit [`claude_code_project.mcp.json`](claude_code_project.mcp.json) as `.mcp.json` | `.mcp.json` expands `${STASHGAMMA_API_KEY}`, so the file holds no secret |
| Cursor | [`cursor_mcp.json`](cursor_mcp.json) → `.cursor/mcp.json` | uses `${env:STASHGAMMA_API_KEY}` |

**Tested in this repo:** the protocol itself (handshake, tool list, calls) against the live server and the local demo server, through this repo's Python and Node clients. **Not run here:** the three chat apps themselves. If a client's UI differs from the above, the endpoint and header are what matter.

### Make it read-only in Claude Code

Merge [`claude_code_settings.read-only.json`](claude_code_settings.read-only.json) into `.claude/settings.json`. It denies the four write tools by name, so they cannot be called even if the model tries.

## Use it from code

Python ([`examples/05_mcp_discover_tools.py`](../examples/05_mcp_discover_tools.py), [`06_mcp_call_tools.py`](../examples/06_mcp_call_tools.py)):

```python
from stashgamma import McpClient, McpToolError
m = McpClient()                      # STASHGAMMA_API_KEY
m.initialize()
try:
    data = m.call_tool("get_eod_data", {"symbol": "AAPL", "interval": "monthly"})
except McpToolError as e:            # bad symbol, rate limit, no data: the server's own sentence
    print(e)
```

Node, no dependencies: [`examples/node/mcp_quickstart.mjs`](../examples/node/mcp_quickstart.mjs).

Raw protocol, so you can see what goes over the wire:

```bash
curl -s https://www.stashgamma.com/api/dataapi/mcp \
  -H 'content-type: application/json' -H 'accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

Tool failures come back as a normal result with `isError: true` and a readable reason, not as a protocol error.

## Official SDK instead

This repo's client is 100 lines on purpose. With the official Python SDK:

```python
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

async with streamablehttp_client(URL, headers={"X-Api-Key": key}) as (r, w, _):
    async with ClientSession(r, w) as session:
        await session.initialize()
        result = await session.call_tool("get_eod_data", {"symbol": "QQQ"})
```
