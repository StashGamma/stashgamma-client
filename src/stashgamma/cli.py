"""Command line: `python -m stashgamma <command>`  (or `stashgamma <command>` after pip install).

    eod SYMBOL            daily/weekly/monthly... bars, table / json / csv
    mcp tools|call|usage  talk to the MCP endpoint
    tax preview FILE      offline check of a 1099-B CSV before you upload it
    demo                  guided tour of every component against a local synthetic server (no key needed)
    demo-server           run that local server so other tools (Claude Desktop, curl, Node) can try it

Add --demo to eod/mcp to use the local synthetic server instead of the live service.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import replace
from importlib import resources

from . import DEMO_KEY, DemoServer, McpClient, StashGammaClient, StashGammaError, session, mask_key
from .tax import preview_file


def _banner(s) -> None:
    if s.demo:
        print("[demo] local server, SYNTHETIC data. Set STASHGAMMA_API_KEY to use the live service.", file=sys.stderr)


def _print_bars(res, fmt: str) -> None:
    if fmt == "json":
        print(json.dumps({"symbol": res.symbol, "interval": res.interval, "from": res.date_from, "to": res.date_to,
                          "count": res.count, "bars": res.bars,
                          **({"price_basis": res.price_basis, "dividends_applied": res.dividends_applied} if res.price_basis else {})}, indent=2))
        return
    cols = ["date", "open", "high", "low", "close", "volume"]
    extra = [c for c in ("start", "end", "days") if res.bars and c in res.bars[0]]
    cols += extra
    if fmt == "csv":
        w = csv.writer(sys.stdout, lineterminator="\n")
        w.writerow(cols)
        for b in res.bars:
            w.writerow([b.get(c, "") for c in cols])
        return
    basis = f", {res.price_basis}" if res.price_basis else ""
    print(f"{res.symbol} {res.interval} {res.date_from} -> {res.date_to}: {res.count} bars{basis}")
    print("  ".join(f"{c:>10}" for c in cols))
    for b in res.bars:
        print("  ".join(f"{b.get(c, ''):>10}" for c in cols))
    if res.rate_limit:
        rl = res.rate_limit
        print(f"\nquota left: {rl.get('remaining_hour', '?')}/h  {rl.get('remaining_day', '?')}/day  {rl.get('remaining_week', '?')}/wk  ({rl.get('plan', '?')} plan)")


def cmd_eod(a) -> int:
    with session(a.demo) as s:
        _banner(s)
        res = s.rest.eod(a.symbol, a.date_from, a.date_to, a.interval, a.adjusted)
        _print_bars(res, a.format)
    return 0


def cmd_mcp(a) -> int:
    if getattr(a, "live", False):  # keyless discovery against the real server: no key, no demo
        return _mcp_tools(McpClient(), a)
    with session(a.demo) as s:
        _banner(s)
        return _mcp_run(s.mcp, a)


def _mcp_tools(mcp: McpClient, a) -> int:
    mcp.initialize()
    print(f"server: {mcp.server_info.get('name')} {mcp.server_info.get('version')}   ({mcp.url})")
    for t in mcp.list_tools(read_only=a.read_only):
        ann = t.get("annotations") or {}
        kind = "read-only" if ann.get("readOnlyHint") else ("WRITES+DESTRUCTIVE" if ann.get("destructiveHint") else "WRITES")
        args = ", ".join((t.get("inputSchema") or {}).get("properties", {}))
        print(f"  {t['name']:<26} {kind:<18} ({args})")
    return 0


def _mcp_run(mcp: McpClient, a) -> int:
    mcp.allow_writes = getattr(a, "allow_writes", False)
    if a.mcp_cmd == "tools":
        return _mcp_tools(mcp, a)
    if a.mcp_cmd == "call":
        out = mcp.call_tool(a.tool, json.loads(a.args or "{}"))
        print(json.dumps(out, indent=2) if not isinstance(out, str) else out)
    else:
        print(json.dumps(mcp.usage(), indent=2))
    return 0


def cmd_tax(a) -> int:
    prev = preview_file(a.file)
    print(prev.format())
    return 0 if prev.rows else 1


def cmd_demo_server(a) -> int:
    srv = DemoServer(port=a.port)
    print(f"Demo server (SYNTHETIC data) on http://127.0.0.1:{srv.port}")
    print(f"  REST  {srv.base_url}/eod/QQQ")
    print(f"  MCP   {srv.mcp_url}")
    print(f"  key   {DEMO_KEY}   (header X-Api-Key)")
    print("Ctrl+C to stop.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


# ----------------------------------------------------------------------------- tour
def _h(title: str) -> None:
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


def cmd_demo(a) -> int:
    """One pass through every component. Offline. Output is reproducible (fixed synthetic dates)."""
    from .errors import AuthError, BadRequestError, NotFoundError, RateLimitError, WriteToolBlocked

    with session(force_demo=True) as s:
        print("StashGamma client tour. Local demo server, SYNTHETIC data: nothing here is a real price.")

        _h("1. REST: daily bars   GET /eod/QQQ?from=2026-12-01&to=2026-12-28")
        r = s.rest.eod("QQQ", "2026-12-01", "2026-12-28")
        _print_bars(replace(r, bars=r.bars[-5:]), "table")

        _h("2. REST: weekly candles   interval=weekly (start/end/days show partial edge weeks)")
        r = s.rest.eod("QQQ", "2026-11-02", "2026-12-28", interval="weekly")
        _print_bars(r, "table")

        _h("3. REST: raw vs dividend-adjusted   adjusted=true")
        raw = s.rest.eod("SPY", "2020-01-02", "2020-01-10")
        adj = s.rest.eod("SPY", "2020-01-02", "2020-01-10", adjusted=True)
        print(f"first close  raw {raw.bars[0]['close']}   adjusted {adj.bars[0]['close']}   basis={adj.price_basis!r}  dividends_applied={adj.dividends_applied}")
        print("(volume is never adjusted; the response always says which basis you got)")

        _h("4. REST: errors become typed exceptions")
        for label, call in (
            ("unknown symbol", lambda: s.rest.eod("ZZZZ")),
            ("from after to", lambda: s.rest.eod("QQQ", "2026-12-28", "2026-12-01")),
            ("bad key", lambda: StashGammaClient("sg_live_wrong", base_url=s.rest.base_url).eod("QQQ")),
        ):
            try:
                call()
            except (NotFoundError, BadRequestError, AuthError) as e:
                print(f"{label:<16} -> {type(e).__name__}: {e}")

        _h("5. REST: 429 rate limit (Retry-After is honoured, capped by max_wait)")
        print("The demo server answers 429 (Retry-After: 1) to its first two RATELIMIT requests.")
        try:
            StashGammaClient(s.rest.api_key, base_url=s.rest.base_url, max_retries=0).eod("RATELIMIT", "2026-12-01")
        except RateLimitError as e:
            print(f"max_retries=0 -> RateLimitError, retry_after={e.retry_after}s: {e}")
        print("default client (max_retries=2): second 429 arrives, it waits 1s, retries, succeeds...")
        r = s.rest.eod("RATELIMIT", "2026-12-01", "2026-12-28")
        print(f"got {r.count} bars after backing off")

        _h("6. MCP: handshake + the real tool menu (works without a key)")
        m = s.mcp
        info = m.initialize()
        print(f"server: {m.server_info['name']}   protocol {info['protocolVersion']}")
        for t in m.list_tools():
            ann = t.get("annotations") or {}
            kind = "read-only" if ann.get("readOnlyHint") else ("WRITES+DESTRUCTIVE" if ann.get("destructiveHint") else "WRITES")
            print(f"  {t['name']:<26} {kind}")
        live = json.loads(resources.files("stashgamma").joinpath("data/mcp-tools-live-2026-12-29.json").read_text("utf-8"))
        n_ro = sum(1 for t in live["tools"] if (t.get("annotations") or {}).get("readOnlyHint"))
        print(f"(this is the live server's own list, captured {live['captured']}: {len(live['tools'])} tools, {n_ro} read-only)")

        _h("7. MCP: call tools   get_eod_data, get_latest_quote, get_api_usage")
        d = m.call_tool("get_eod_data", {"symbol": "NVDA", "interval": "monthly", "from": "2026-07-01", "to": "2026-12-28"})
        print(f"get_eod_data  NVDA monthly -> {d['count']} bars, last {d['bars'][-1]['date']} close {d['bars'][-1]['close']}")
        q = m.call_tool("get_latest_quote", {"symbol": "NVDA"})
        print(f"get_latest_quote NVDA -> {q['date']} close {q['close']} ({q['change_percent']:+.2f}%)")
        u = m.usage()
        print(f"get_api_usage -> plan {u['plan']}, remaining {u['remaining']}")

        _h("8. MCP: write tools are blocked unless you opt in")
        try:
            m.call_tool("clear_portfolio", {"confirm": True})
        except WriteToolBlocked as e:
            print(f"WriteToolBlocked: {e}")

        _h("9. Tax Center: preflight a 1099-B CSV offline (nothing is uploaded or saved)")
        path = _sample_path()
        if path:
            print(f"file: {path}\n")
            print(preview_file(path).format())
        else:
            print("(tax/sample/tax-1099b-sample.csv not found next to this install; run the tour from a clone of the repo)")

        print("\nThat was every component. Next: README.md, mcp/ (Claude Desktop/Code/Cursor), tax/README.md (upload steps).")
    return 0


def _sample_path() -> str | None:
    import os

    here = os.path.dirname(os.path.abspath(__file__))
    for rel in ("../../tax/sample/tax-1099b-sample.csv", "tax/sample/tax-1099b-sample.csv"):
        p = os.path.normpath(os.path.join(here, rel))
        if os.path.exists(p):
            return os.path.relpath(p)
    return None


# ------------------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="stashgamma", description="StashGamma client: Data API, MCP, 1099-B preflight, demo.")
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("eod", help="OHLCV bars for a symbol")
    e.add_argument("symbol")
    e.add_argument("--from", dest="date_from", metavar="YYYY-MM-DD")
    e.add_argument("--to", dest="date_to", metavar="YYYY-MM-DD")
    e.add_argument("--interval", default="daily", choices=["daily", "weekly", "monthly", "quarterly", "yearly"])
    e.add_argument("--adjusted", action="store_true", help="dividend-adjusted prices")
    e.add_argument("--format", default="table", choices=["table", "json", "csv"])
    e.add_argument("--demo", action="store_true", help="use the local synthetic server")
    e.set_defaults(func=cmd_eod)

    m = sub.add_parser("mcp", help="talk to the MCP endpoint")
    ms = m.add_subparsers(dest="mcp_cmd", required=True)
    t = ms.add_parser("tools", help="list tools (no key needed on the live server)")
    t.add_argument("--read-only", action="store_true")
    t.add_argument("--live", action="store_true", help="ask the real server (no key needed for the tool list)")
    c = ms.add_parser("call", help="call one tool")
    c.add_argument("tool")
    c.add_argument("--args", help='JSON, e.g. \'{"symbol":"QQQ"}\'')
    c.add_argument("--allow-writes", action="store_true", help="permit tools that change your portfolio")
    ms.add_parser("usage", help="quota (free, does not count against it)")
    for sp in (t, c, ms.choices["usage"]):
        sp.add_argument("--demo", action="store_true")
    m.set_defaults(func=cmd_mcp)

    x = sub.add_parser("tax", help="1099-B helpers (offline)")
    xs = x.add_subparsers(dest="tax_cmd", required=True)
    pv = xs.add_parser("preview", help="total and sanity-check a 1099-B CSV before uploading it")
    pv.add_argument("file")
    pv.set_defaults(func=cmd_tax)

    d = sub.add_parser("demo", help="guided tour of every component (offline, synthetic data)")
    d.set_defaults(func=cmd_demo)
    ds = sub.add_parser("demo-server", help="run the local synthetic server")
    ds.add_argument("--port", type=int, default=8787)
    ds.set_defaults(func=cmd_demo_server)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except StashGammaError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
