"""REST client for the StashGamma EOD Data API.

    from stashgamma import StashGammaClient
    sg = StashGammaClient()                       # reads STASHGAMMA_API_KEY
    res = sg.eod("QQQ", "2026-07-01", "2026-08-01")
    print(res.count, res.bars[0])

Nothing is cached or written to disk. StashGamma's Terms (Section 7.5) limit how long API output may be
kept, so keeping data is a decision for the caller, not a side effect of this library.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import quote

import requests

from .errors import (
    AuthError,
    BadRequestError,
    NotFoundError,
    RateLimitError,
    ServerError,
    StashGammaError,
)

DEFAULT_BASE_URL = "https://www.stashgamma.com/api/dataapi/v1"
INTERVALS = ("daily", "weekly", "monthly", "quarterly", "yearly")
_SYMBOL_RE = re.compile(r"^[A-Za-z0-9.\-^]{1,12}$")


def mask_key(key: str | None) -> str:
    """'sg_live_abcd...wxyz' -> 'sg_live_abcd…wxyz'. Never print a full key."""
    if not key:
        return "<none>"
    return key if len(key) <= 16 else f"{key[:12]}…{key[-4:]}"


@dataclass
class EodResult:
    """One /eod response.

    bars          list of dicts: date, open, high, low, close, volume. Aggregated bars (weekly and up)
                  also carry start, end and days so a partial edge period is visible.
    price_basis   only when adjusted=True, e.g. "dividend-adjusted".
    rate_limit    remaining/limit counters parsed from the X-RateLimit-* headers (may be empty).
    """

    symbol: str
    interval: str
    date_from: str
    date_to: str
    count: int
    bars: list[dict[str, Any]]
    price_basis: str | None = None
    dividends_applied: int | None = None
    rate_limit: dict[str, Any] = field(default_factory=dict)
    demo: bool = False

    def to_dataframe(self):
        """Bars as a pandas DataFrame indexed by `date`. Needs `pip install pandas`."""
        try:
            import pandas as pd
        except ImportError as exc:  # pragma: no cover - exercised only without pandas
            raise StashGammaError("to_dataframe() needs pandas: pip install pandas") from exc
        df = pd.DataFrame(self.bars)
        if not df.empty:
            df = df.set_index("date")
        return df


class StashGammaClient:
    """Thin, dependency-light wrapper over GET /eod/{symbol}.

    max_retries / max_wait: on a 429 the client sleeps for the server's Retry-After and tries again,
    but only if that wait is <= max_wait seconds. An hour-long wait raises RateLimitError instead of
    freezing your script.
    """

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 15.0,
        max_retries: int = 2,
        max_wait: float = 30.0,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.api_key = api_key or os.environ.get("STASHGAMMA_API_KEY")
        self.base_url = (base_url or os.environ.get("STASHGAMMA_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.max_wait = max_wait
        self._session = session or requests.Session()
        self._sleep = sleep
        self.last_rate_limit: dict[str, Any] = {}

    def __repr__(self) -> str:
        return f"StashGammaClient(base_url={self.base_url!r}, api_key={mask_key(self.api_key)!r})"

    # ------------------------------------------------------------------ public
    def eod(
        self,
        symbol: str,
        date_from: str | None = None,
        date_to: str | None = None,
        interval: str = "daily",
        adjusted: bool = False,
    ) -> EodResult:
        """OHLCV bars for one symbol.

        interval  daily (default), weekly, monthly, quarterly or yearly. Bars above daily are
                  aggregated from the daily bars inside the date range.
        adjusted  True asks for dividend-adjusted prices (volume unchanged). The default is the raw,
                  split-adjusted series. The response says which basis it used in `price_basis`.
        """
        if not self.api_key:
            raise AuthError("No API key. Set STASHGAMMA_API_KEY (free key: Profile > Developer API).")
        if not _SYMBOL_RE.match(symbol or ""):
            raise BadRequestError(f"Not a ticker symbol: {symbol!r}")
        if interval not in INTERVALS:
            raise BadRequestError(f"interval must be one of {', '.join(INTERVALS)}")

        params: dict[str, str] = {}
        if date_from:
            params["from"] = date_from
        if date_to:
            params["to"] = date_to
        if interval != "daily":
            params["interval"] = interval
        if adjusted:
            params["adjusted"] = "true"

        resp = self._get(f"/eod/{quote(symbol.upper(), safe='')}", params)
        body = resp.json()
        return EodResult(
            symbol=body["symbol"],
            interval=body.get("interval", interval),
            date_from=body.get("from", ""),
            date_to=body.get("to", ""),
            count=body.get("count", len(body.get("bars", []))),
            bars=body.get("bars", []),
            price_basis=body.get("price_basis"),
            dividends_applied=body.get("dividends_applied"),
            rate_limit=self.last_rate_limit,
            demo=resp.headers.get("X-StashGamma-Demo") == "synthetic",
        )

    # ----------------------------------------------------------------- private
    def _get(self, path: str, params: dict[str, str]) -> requests.Response:
        url = f"{self.base_url}{path}"
        headers = {"X-Api-Key": self.api_key, "Accept": "application/json", "User-Agent": "stashgamma-client/0.1"}
        attempt = 0
        while True:
            try:
                resp = self._session.get(url, params=params, headers=headers, timeout=self.timeout)
            except requests.RequestException as exc:
                raise ServerError(f"Network error calling {url}: {exc.__class__.__name__}") from exc

            self.last_rate_limit = parse_rate_limit(resp.headers)
            if resp.status_code == 429:
                retry_after = _int(resp.headers.get("Retry-After"), 5)
                if attempt < self.max_retries and retry_after <= self.max_wait:
                    self._sleep(retry_after)
                    attempt += 1
                    continue
                raise RateLimitError(_message(resp), retry_after=retry_after, headers=dict(resp.headers))
            if resp.ok:
                return resp
            _raise_for_status(resp)


# ---------------------------------------------------------------------- helpers
def parse_rate_limit(headers) -> dict[str, Any]:
    """Collect X-RateLimit-* headers into {'plan': 'free', 'remaining_hour': 299, 'limit_hour': 300, ...}."""
    out: dict[str, Any] = {}
    plan = headers.get("X-RateLimit-Plan")
    if plan:
        out["plan"] = plan
    for window in ("Hour", "Day", "Week"):
        for kind in ("Remaining", "Limit"):
            raw = headers.get(f"X-RateLimit-{kind}-{window}")
            if raw is not None and str(raw).lstrip("-").isdigit():
                out[f"{kind.lower()}_{window.lower()}"] = int(raw)
    return out


def _int(value, default: int) -> int:
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return default


def _message(resp: requests.Response) -> str:
    try:
        return str(resp.json().get("error") or resp.reason)
    except ValueError:
        return resp.reason or f"HTTP {resp.status_code}"


def _raise_for_status(resp: requests.Response) -> None:
    msg = _message(resp)
    code = resp.status_code
    if code == 400:
        raise BadRequestError(msg)
    if code in (401, 403):
        raise AuthError(msg)
    if code == 404:
        raise NotFoundError(msg)
    raise ServerError(f"HTTP {code}: {msg}")
