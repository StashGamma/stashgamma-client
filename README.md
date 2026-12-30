# StashGamma client

[![CI](https://github.com/stashgamma/stashgamma-client/actions/workflows/ci.yml/badge.svg)](https://github.com/stashgamma/stashgamma-client/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A small Python client, a command line, and runnable demos for every developer-facing part of [StashGamma](https://www.stashgamma.com):

| Component | What it is | Try it (no API key needed) | Guide |
|---|---|---|---|
| **EOD Data API** | End-of-day OHLCV bars over REST: daily, weekly, monthly, quarterly, yearly; optional dividend-adjusted prices | `python examples/01_rest_quickstart.py` | [REST](#1-the-rest-api) |
| **MCP server** | The same data (plus options and portfolio tools) for Claude, Cursor and other agents | `python -m stashgamma mcp tools --live` | [mcp/README.md](mcp/README.md) |
| **1099-B Tax Center** | Combine broker 1099-B files into one Form 8949 / Schedule D view, in your browser | `python examples/07_tax_preflight.py` | [tax/README.md](tax/README.md) |
| **Demo server** | A local stand-in with synthetic data, so everything above runs offline and in CI | `python -m stashgamma demo-server` | [below](#the-demo-server) |

**Not financial advice, not tax advice.** The demo server's prices are invented. The tax helpers are arithmetic on the rows in your file.

## Try it in 60 seconds

```bash
git clone https://github.com/stashgamma/stashgamma-client.git && cd stashgamma-client
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m stashgamma demo                           # a guided tour of every component, offline
```

The tour makes REST calls, MCP calls, triggers every error path and checks a 1099-B CSV, all against a local server in a few seconds. Its full output is saved in [docs/demo-output.txt](docs/demo-output.txt).

## Gallery

Each row is something you can run today. Output is from the demo server unless it says LIVE.

| # | Demo | Command | You see |
|---|---|---|---|
| 1 | Daily bars | `python examples/01_rest_quickstart.py` | 19 daily bars, first five printed |
| 2 | Weekly/monthly/quarterly/yearly + adjusted | `python examples/02_intervals_and_adjusted.py` | `days=` on partial edge periods; raw vs `dividend-adjusted` close |
| 3 | Quota and 429 backoff | `python examples/03_rate_limits.py` | remaining requests per hour/day/week; `RateLimitError(retry_after=1)` |
| 4 | pandas research | `python examples/04_pandas_research.py` | SMA20/SMA50 and daily-return stats from `to_dataframe()` |
| 5 | MCP tool menu | `python examples/05_mcp_discover_tools.py` | 10 tools, each marked read-only / writes / destructive |
| 6 | MCP tool calls | `python examples/06_mcp_call_tools.py` | data calls, a tool error, a blocked write |
| 7 | 1099-B preflight | `python examples/07_tax_preflight.py` | per-box totals, wash-sale row count, row-level warnings |
| 8 | Tax Center end to end | `node tax/walkthrough.mjs` | uploads the sample on the live site, saves screenshots and the Form 8949 CSV + TXF |
| 9 | Node REST / MCP | `node examples/node/rest_quickstart.mjs` | same calls without Python (Node 18+; walkthrough needs 22+) |
| 10 | LIVE keyless MCP | `python -m stashgamma mcp tools --live` | the real server's tool list; no key needed |

## 1. The REST API

```bash
curl -H "X-Api-Key: $STASHGAMMA_API_KEY" \
  "https://www.stashgamma.com/api/dataapi/v1/eod/QQQ?from=2026-12-01&to=2026-12-28&interval=weekly"
```

| Parameter | Meaning |
|---|---|
| `from`, `to` | `YYYY-MM-DD`. Defaults: `to` = today; `from` = 30 days before `to` (daily), longer windows for coarser intervals |
| `interval` | `daily` (default), `weekly`, `monthly`, `quarterly`, `yearly`. Coarser bars are built from the daily bars inside your range and carry `start`, `end`, `days` |
| `adjusted` | `true` returns dividend-adjusted prices (volume unchanged) and adds `price_basis` and `dividends_applied` |

Python:

```python
from stashgamma import StashGammaClient

sg = StashGammaClient()                      # reads STASHGAMMA_API_KEY
res = sg.eod("QQQ", "2026-12-01", "2026-12-28", interval="weekly")
print(res.count, res.bars[0], res.rate_limit)
df = res.to_dataframe()                      # pip install pandas
```

| Status | Raised as | When |
|---|---|---|
| 400 | `BadRequestError` | inverted or malformed dates, unknown interval |
| 401 | `AuthError` | missing, invalid, expired or revoked key |
| 404 | `NotFoundError` | no data for that symbol (or no dividend history for `adjusted=true`) |
| 429 | `RateLimitError` | a plan window is used up. Short `Retry-After` waits are slept through; long ones raise at once |

Free plan limits (from the docs): 300 requests/hour, 800/day, 4,000/week. Every response carries `X-RateLimit-*` headers; the client parses them into `res.rate_limit`.

### Get a key

Sign in at stashgamma.com, open **Profile → Developer API**, choose **Get free key**, then:

```bash
export STASHGAMMA_API_KEY=sg_live_...        # PowerShell: $env:STASHGAMMA_API_KEY = "sg_live_..."
```

The key goes in the `X-Api-Key` header only. This client never puts it in a URL and never prints it (`repr()` shows `sg_live_abcd…wxyz`).

### What the data is, and is not

Official wording from the service: end-of-day, not real-time or intraday; prices are split-adjusted at the source and **not** dividend-adjusted unless you pass `adjusted=true`; history is regenerated and overwritten nightly with no revision history or as-of query, so it is **not point-in-time** data. Pick one price basis per study.

### Keeping data: the 120-day rule

StashGamma's [Terms, Section 7.5](https://www.stashgamma.com/terms#retention) limit how long API output (and any database or file containing it) may be kept: 120 days after retrieval, then delete it or fetch it again. Your own models, rules, notes and statistics that do not contain or rebuild the data are outside that limit. Read the Terms for the exact wording.

So this library **stores nothing**: no cache, no files, and the CLI prints to stdout. If you save output, the clock is yours to watch. `.gitignore` excludes `data-out/` so downloads do not end up in a repo.

## 2. MCP

Endpoint `https://www.stashgamma.com/api/dataapi/mcp` (Streamable HTTP, stateless, JSON responses, same key and quota as REST). The tool list and handshake need no key; calls do.

```python
from stashgamma import McpClient
mcp = McpClient()                                   # reads STASHGAMMA_API_KEY
mcp.initialize()
print([t["name"] for t in mcp.list_tools(read_only=True)])
bars = mcp.call_tool("get_eod_data", {"symbol": "QQQ", "interval": "weekly"})
```

The server also offers tools that **change your StashGamma portfolio** (add, import, remove, clear). `McpClient` refuses them unless you pass `allow_writes=True`, reading the server's own `readOnlyHint` annotation. Client configs for Claude Desktop, Claude Code and Cursor, with a deny list for the write tools, are in [mcp/](mcp/README.md).

## 3. The 1099-B Tax Center

The Tax Center runs in your browser tab. Your file is read there, not uploaded. [tax/README.md](tax/README.md) has the step-by-step with screenshots, the sample files, and two ways to try it from this repo: an offline CSV preflight and a scripted walkthrough of the live page.

## The demo server

```bash
python -m stashgamma demo-server --port 8787
# REST  http://127.0.0.1:8787/api/dataapi/v1/eod/QQQ      MCP  http://127.0.0.1:8787/api/dataapi/mcp
# key   sg_demo_0000000000000000demo
```

Same paths, parameters, status codes, headers and JSON shapes as the real service; the numbers are seeded random walks and every response carries `X-StashGamma-Demo: synthetic`. Its tool list is the live server's own (captured 2026-12-29), but only `get_eod_data`, `get_latest_quote` and `get_api_usage` run. Two symbols exist to show error handling: `ZZZZ` → 404, `RATELIMIT` → two 429s then success.

Point any client at it: `STASHGAMMA_BASE_URL=http://127.0.0.1:8787/api/dataapi/v1`, `STASHGAMMA_MCP_URL=http://127.0.0.1:8787/api/dataapi/mcp`.

## Safety and privacy

- **Keys:** header only, never logged, `.env` ignored, a test fails the build if a key-shaped string is committed.
- **Writes are opt-in:** four MCP tools change your portfolio; the client blocks them by default.
- **Broker connections** inside StashGamma are read-only by design: a connection cannot place orders or move money.
- **Tax files:** `stashgamma.tax` imports no network code and writes no files (a test enforces it).

## Tests

```bash
python -m pytest -q                                   # offline suite, no key, no network
STASHGAMMA_LIVE=1 python -m pytest tests/test_live_keyless.py   # contract check against the real server, no key
```

CI runs the offline suite on Python 3.10 and 3.12, runs the Node examples against the demo server, and runs the keyless live check weekly to catch changes in the server's tool menu.

## Layout

```
src/stashgamma/   client.py (REST)  mcp.py (MCP)  tax.py (preflight)  demo_server.py  cli.py
examples/         01-07 Python scripts, node/ (REST + MCP)
mcp/              client configs + tool table
tax/              guide, sample files, sample/output (real exports of the sample), walkthrough.mjs
docs/             demo-output.txt, screenshots/
tests/            offline suite + live keyless contract test
```

## License

MIT, see [LICENSE](LICENSE). That covers this code only: the StashGamma service, its data and its [Terms](https://www.stashgamma.com/terms) are separate. Sample 1099-B files are fictional and marked as such.
