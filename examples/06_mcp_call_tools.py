"""06 - MCP: call tools the way an agent would, with the safety rail on.

get_eod_data / get_latest_quote count as one request each; get_api_usage is free. Tool failures (bad
symbol, rate limit) come back as McpToolError with the server's own sentence, so a script can react.
"""
from stashgamma import McpToolError, WriteToolBlocked, session

with session() as s:
    print(f"mode: {s.mode}")
    m = s.mcp
    m.initialize()

    bars = m.call_tool("get_eod_data", {"symbol": "AAPL", "interval": "weekly", "from": "2026-10-01", "to": "2026-12-28"})
    print(f"get_eod_data      -> {bars['count']} weekly bars, last close {bars['bars'][-1]['close']}")

    q = m.call_tool("get_latest_quote", {"symbol": "AAPL"})
    print(f"get_latest_quote  -> {q['date']} close {q['close']} ({q['change_percent']:+.2f}% vs prior close)")

    print(f"get_api_usage     -> remaining {m.usage()['remaining']}")

    try:
        m.call_tool("get_eod_data", {"symbol": "ZZZZ"})
    except McpToolError as e:
        print(f"bad symbol        -> McpToolError: {e}")

    try:
        m.call_tool("clear_portfolio", {"confirm": True})
    except WriteToolBlocked as e:
        print(f"write tool        -> WriteToolBlocked: {e}")
