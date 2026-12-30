"""A local stand-in for the StashGamma Data API and MCP endpoint, serving SYNTHETIC data.

Why it exists: every example, test and CI run in this repo works with no API key, no account and no
network. The shapes (paths, parameters, status codes, headers, JSON bodies, tool schemas) follow the
real service; the numbers are invented random walks. Never trade on them.

    python -m stashgamma demo-server            # runs until Ctrl+C, prints URLs and a demo key
    with DemoServer() as srv: ...               # in-process, port chosen by the OS

The tool list is the live server's own (captured 2026-12-29); only the three data tools actually run.

Special symbols for showing error handling: ZZZZ answers 404; RATELIMIT answers 429 (Retry-After: 1)
for its first two requests, then succeeds.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import threading
from datetime import date, timedelta
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

DEMO_KEY = "sg_demo_0000000000000000demo"
DEMO_LAST_DATE = date(2026, 12, 28)  # fixed so output is reproducible
DEMO_FIRST_DATE = date(2010, 1, 4)
PLAN = {"name": "free", "hour": 300, "day": 800, "week": 4000}
INTERVALS = ("daily", "weekly", "monthly", "quarterly", "yearly")
_DEFAULT_SPAN_DAYS = {"daily": 30, "weekly": 365, "monthly": 1826, "quarterly": 5479, "yearly": 5479}
_SYMBOL_RE = re.compile(r"^[A-Za-z0-9.\-^]{1,12}$")
_DEMO_TOOLS = ("get_eod_data", "get_latest_quote", "get_api_usage")
_FIXED_HOLIDAYS = {(1, 1), (7, 4), (12, 25)}  # the demo calendar is weekdays minus these three, nothing smarter


# ------------------------------------------------------------------ synthetic data
@lru_cache(maxsize=64)
def _series(symbol: str) -> tuple[dict[str, Any], ...]:
    """Deterministic business-day OHLCV random walk for a symbol (raw prices)."""
    seed = int(hashlib.sha256(symbol.encode()).hexdigest()[:12], 16)
    rng = random.Random(seed)
    price = 40 + (seed % 360)
    d = DEMO_FIRST_DATE
    bars = []
    while d <= DEMO_LAST_DATE:
        if d.weekday() < 5 and (d.month, d.day) not in _FIXED_HOLIDAYS:
            o = price * (1 + rng.gauss(0, 0.003))
            c = o * math.exp(0.00015 + 0.013 * rng.gauss(0, 1))
            h = max(o, c) * (1 + abs(rng.gauss(0, 0.004)))
            lo = min(o, c) * (1 - abs(rng.gauss(0, 0.004)))
            bars.append(
                {
                    "date": d.isoformat(),
                    "open": round(o, 2),
                    "high": round(h, 2),
                    "low": round(lo, 2),
                    "close": round(c, 2),
                    "volume": int(2_000_000 * (0.6 + rng.random())),
                }
            )
            price = c
        d += timedelta(days=1)
    return tuple(bars)


def _ex_dividend_factors(bars: tuple[dict[str, Any], ...]) -> tuple[list[float], int]:
    """Per-bar multiplier for the demo's invented quarterly dividend (0.55% of price, ex-date ~15th of Mar/Jun/Sep/Dec)."""
    factors = [1.0] * len(bars)
    ex_idx = []
    seen = set()
    for i, b in enumerate(bars):
        y, m, day = (int(x) for x in b["date"].split("-"))
        key = (y, m)
        if m in (3, 6, 9, 12) and day >= 15 and key not in seen and i > 0:
            seen.add(key)
            ex_idx.append(i)
    running = 1.0
    nxt = len(ex_idx) - 1
    for i in range(len(bars) - 1, -1, -1):
        while nxt >= 0 and ex_idx[nxt] > i:
            running *= 1 - 0.0055
            nxt -= 1
        factors[i] = running
    return factors, len(ex_idx)


def _adjusted(bars: tuple[dict[str, Any], ...]) -> tuple[list[dict[str, Any]], int]:
    factors, n = _ex_dividend_factors(bars)
    out = []
    for b, f in zip(bars, factors):
        nb = dict(b)
        for k in ("open", "high", "low", "close"):
            nb[k] = round(b[k] * f, 4)
        out.append(nb)
    return out, n


def _period(d: date, interval: str) -> str:
    if interval == "weekly":
        return (d - timedelta(days=d.weekday())).isoformat()
    if interval == "monthly":
        return f"{d.year}-{d.month:02d}"
    if interval == "quarterly":
        return f"{d.year}-Q{(d.month - 1) // 3 + 1}"
    return str(d.year)


def _aggregate(bars: list[dict[str, Any]], interval: str) -> list[dict[str, Any]]:
    if interval == "daily":
        return bars
    groups: dict[str, list[dict[str, Any]]] = {}
    for b in bars:
        groups.setdefault(_period(date.fromisoformat(b["date"]), interval), []).append(b)
    out = []
    for label, g in groups.items():
        out.append(
            {
                "date": label,
                "start": g[0]["date"],
                "end": g[-1]["date"],
                "days": len(g),
                "open": g[0]["open"],
                "high": max(x["high"] for x in g),
                "low": min(x["low"] for x in g),
                "close": g[-1]["close"],
                "volume": sum(x["volume"] for x in g),
            }
        )
    return out


class RequestError(Exception):
    def __init__(self, status: int, message: str, headers: dict[str, str] | None = None):
        super().__init__(message)
        self.status, self.message, self.headers = status, message, headers or {}


def _parse_date(raw: str, name: str) -> date:
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise RequestError(400, f"{name} must be a date in YYYY-MM-DD format") from None


def build_eod(symbol: str, frm: str | None, to: str | None, interval: str, adjusted: bool) -> dict[str, Any]:
    """The /eod body (shared by REST and the MCP tool)."""
    symbol = symbol.upper()
    if not _SYMBOL_RE.match(symbol):
        raise RequestError(400, "Invalid symbol")
    if interval not in INTERVALS:
        raise RequestError(400, f"interval must be one of {', '.join(INTERVALS)}")
    if symbol == "ZZZZ":
        raise RequestError(404, f"No EOD data for symbol {symbol}")
    end = min(_parse_date(to, "to"), DEMO_LAST_DATE) if to else DEMO_LAST_DATE
    start = _parse_date(frm, "from") if frm else end - timedelta(days=_DEFAULT_SPAN_DAYS[interval])
    if start > end:
        raise RequestError(400, "from must not be after to")
    raw = _series(symbol)
    body_extra: dict[str, Any] = {}
    if adjusted:
        rows, n = _adjusted(raw)
        body_extra = {"price_basis": "dividend-adjusted", "dividends_applied": n}
    else:
        rows = list(raw)
    window = [b for b in rows if start.isoformat() <= b["date"] <= end.isoformat()]
    bars = _aggregate(window, interval)
    return {
        "symbol": symbol,
        "interval": interval,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "count": len(bars),
        "bars": bars,
        **body_extra,
    }


def build_latest(symbol: str) -> dict[str, Any]:
    symbol = symbol.upper()
    if not _SYMBOL_RE.match(symbol) or symbol == "ZZZZ":
        raise RequestError(404, f"No EOD data for symbol {symbol}")
    last, prev = _series(symbol)[-1], _series(symbol)[-2]
    change = round(last["close"] - prev["close"], 4)
    return {
        "symbol": symbol,
        **last,
        "previous_close": prev["close"],
        "change": change,
        "change_percent": round(change / prev["close"] * 100, 2),
    }


@lru_cache(maxsize=1)
def _live_tool_snapshot() -> dict[str, Any]:
    with resources.files("stashgamma").joinpath("data/mcp-tools-live-2026-12-29.json").open("r", encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------- server
class _State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.used = 0
        self.ratelimit_hits = 0

    def count(self) -> int:
        with self.lock:
            self.used += 1
            return self.used

    def headers(self) -> dict[str, str]:
        u = self.used
        return {
            "X-RateLimit-Plan": PLAN["name"],
            "X-RateLimit-Limit-Hour": str(PLAN["hour"]),
            "X-RateLimit-Remaining-Hour": str(max(0, PLAN["hour"] - u)),
            "X-RateLimit-Limit-Day": str(PLAN["day"]),
            "X-RateLimit-Remaining-Day": str(max(0, PLAN["day"] - u)),
            "X-RateLimit-Limit-Week": str(PLAN["week"]),
            "X-RateLimit-Remaining-Week": str(max(0, PLAN["week"] - u)),
        }


def _make_handler(state: _State):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # silence the default stderr access log
            pass

        # -- helpers
        def _send(self, status: int, body: Any | None, headers: dict[str, str] | None = None) -> None:
            raw = b"" if body is None else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-StashGamma-Demo", "synthetic")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _key_ok(self) -> bool:
            key = self.headers.get("X-Api-Key")
            auth = self.headers.get("Authorization", "")
            if not key and auth.lower().startswith("bearer "):
                key = auth[7:].strip()
            return key == DEMO_KEY

        # -- REST
        def do_GET(self):  # noqa: N802
            path = urlparse(self.path)
            m = re.fullmatch(r"/api/dataapi/v1/eod/([^/]+)", path.path)
            if path.path.rstrip("/") == "/api/dataapi/mcp":
                return self._send(405, {"error": "Method not allowed - MCP requests must be POST"}, {"Allow": "POST, OPTIONS"})
            if not m:
                return self._send(404, {"error": "Not found", "success": False})
            if not self._key_ok():
                return self._send(401, {"error": "Invalid or missing API key", "success": False})
            q = {k: v[0] for k, v in parse_qs(path.query).items()}
            symbol = unquote(m.group(1)).upper()
            try:
                state.count()
                if symbol == "RATELIMIT":
                    with state.lock:
                        state.ratelimit_hits += 1
                        hit = state.ratelimit_hits
                    if hit <= 2:
                        raise RequestError(
                            429,
                            "Rate limit exceeded for the hour window (301/300). Try again in 1s.",
                            {"Retry-After": "1"},
                        )
                body = build_eod(symbol, q.get("from"), q.get("to"), q.get("interval", "daily"), q.get("adjusted") == "true")
                self._send(200, body, state.headers())
            except RequestError as e:
                self._send(e.status, {"error": e.message, "success": False}, {**state.headers(), **e.headers})

        # -- MCP
        def do_POST(self):  # noqa: N802
            if urlparse(self.path).path.rstrip("/") != "/api/dataapi/mcp":
                return self._send(404, {"error": "Not found", "success": False})
            length = int(self.headers.get("Content-Length") or 0)
            try:
                msg = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                return self._send(200, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
            if mid is None and str(method).startswith("notifications/"):
                return self._send(202, None)

            def ok(result):
                self._send(200, {"jsonrpc": "2.0", "id": mid, "result": result})

            def err(code, text):
                self._send(200, {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": text}})

            if method == "initialize":
                return ok(
                    {
                        "protocolVersion": params.get("protocolVersion", "2025-03-26"),
                        "capabilities": {"tools": {"listChanged": True}},
                        "serverInfo": {"name": "stashgamma-demo", "version": "demo"},
                        "instructions": "LOCAL DEMO SERVER - every number is synthetic. It lists the live tool menu but only runs get_eod_data, get_latest_quote and get_api_usage.",
                    }
                )
            if method == "ping":
                return ok({})
            if method == "tools/list":
                # The same 10 tools the live server listed on 2026-12-29. Only the three data tools run here.
                return ok({"tools": _live_tool_snapshot()["tools"]})
            if method == "tools/call":
                return self._tool_call(params, ok, err)
            err(-32601, f"Method not found: {method}")

        def _tool_call(self, params, ok, err):
            name, args = params.get("name"), params.get("arguments") or {}
            if name not in {t["name"] for t in _live_tool_snapshot()["tools"]}:
                return err(-32602, f"Tool {name} not found")

            def text(payload, is_error=False):
                ok({"content": [{"type": "text", "text": payload if isinstance(payload, str) else json.dumps(payload)}], "isError": is_error})

            if not self._key_ok():
                return text("An API key is required to call this tool.", True)
            if name not in _DEMO_TOOLS:
                return text(f"{name} is listed so you can see the real tool menu, but the demo server does not simulate it.", True)
            try:
                if name == "get_api_usage":
                    u = state.used
                    return text(
                        {
                            "plan": PLAN["name"],
                            "used": {"hour": u, "day": u, "week": u},
                            "limits": {"hour": PLAN["hour"], "day": PLAN["day"], "week": PLAN["week"]},
                            "remaining": {w: max(0, PLAN[w] - u) for w in ("hour", "day", "week")},
                        }
                    )
                state.count()
                if name == "get_latest_quote":
                    return text(build_latest(str(args.get("symbol", ""))))
                return text(
                    build_eod(
                        str(args.get("symbol", "")),
                        args.get("from"),
                        args.get("to"),
                        args.get("interval") or "daily",
                        bool(args.get("adjusted")),
                    )
                )
            except RequestError as e:
                text(e.message, True)

    return Handler


class DemoServer:
    """Run the demo service on 127.0.0.1. `port=0` lets the OS pick a free port."""

    def __init__(self, port: int = 0):
        self._state = _State()
        self._httpd = ThreadingHTTPServer(("127.0.0.1", port), _make_handler(self._state))
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return self._httpd.server_address[1]

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/api/dataapi/v1"

    @property
    def mcp_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/api/dataapi/mcp"

    api_key = DEMO_KEY

    def start(self) -> "DemoServer":
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()

    def serve_forever(self) -> None:
        self._httpd.serve_forever()

    def __enter__(self) -> "DemoServer":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()
