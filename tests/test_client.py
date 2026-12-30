import pytest
import requests

from stashgamma import (
    AuthError,
    BadRequestError,
    NotFoundError,
    RateLimitError,
    StashGammaClient,
    mask_key,
)


def test_daily_bars_shape(rest):
    r = rest.eod("qqq", "2026-12-01", "2026-12-28")
    assert r.symbol == "QQQ" and r.interval == "daily"
    assert r.count == len(r.bars) == 19  # 20 weekdays minus the Dec 25 holiday
    assert set(r.bars[0]) == {"date", "open", "high", "low", "close", "volume"}
    assert r.price_basis is None
    assert r.demo is True


def test_weekly_bars_carry_start_end_days(rest):
    r = rest.eod("QQQ", "2026-11-02", "2026-12-28", interval="weekly")
    assert {"start", "end", "days"} <= set(r.bars[0])
    assert r.bars[0]["date"] == "2026-11-02"  # keyed by the Monday
    assert r.bars[-1]["days"] == 1  # partial edge week is visible


def test_monthly_quarterly_yearly_labels(rest):
    assert rest.eod("QQQ", "2026-01-01", "2026-12-28", interval="monthly").bars[0]["date"] == "2026-01"
    assert rest.eod("QQQ", "2026-01-01", "2026-12-28", interval="quarterly").bars[0]["date"] == "2026-Q1"
    assert rest.eod("QQQ", "2025-01-01", "2026-12-28", interval="yearly").bars[0]["date"] == "2025"


def test_adjusted_scales_prices_not_volume(rest):
    raw = rest.eod("SPY", "2020-01-02", "2020-01-10")
    adj = rest.eod("SPY", "2020-01-02", "2020-01-10", adjusted=True)
    assert adj.price_basis == "dividend-adjusted" and adj.dividends_applied
    assert adj.bars[0]["close"] < raw.bars[0]["close"]
    assert adj.bars[0]["volume"] == raw.bars[0]["volume"]


def test_series_is_deterministic(rest):
    a = rest.eod("AAPL", "2026-12-01", "2026-12-28").bars
    b = rest.eod("AAPL", "2026-12-01", "2026-12-28").bars
    assert a == b


def test_errors_map_to_exceptions(rest, srv):
    with pytest.raises(NotFoundError):
        rest.eod("ZZZZ")
    with pytest.raises(BadRequestError):
        rest.eod("QQQ", "2026-12-28", "2026-12-01")
    with pytest.raises(BadRequestError):
        rest.eod("QQQ", "not-a-date")
    with pytest.raises(AuthError):
        StashGammaClient("sg_live_wrong", base_url=srv.base_url).eod("QQQ")


def test_invalid_input_never_leaves_the_machine(srv):
    c = StashGammaClient("k", base_url="http://127.0.0.1:9")  # nothing listens here
    with pytest.raises(BadRequestError):
        c.eod("../etc/passwd")
    with pytest.raises(BadRequestError):
        c.eod("QQQ", interval="hourly")


def test_missing_key_raises_auth_error(srv):
    with pytest.raises(AuthError, match="STASHGAMMA_API_KEY"):
        StashGammaClient(base_url=srv.base_url).eod("QQQ")


def test_429_backs_off_then_succeeds(srv):
    slept = []
    c = StashGammaClient(srv.api_key, base_url=srv.base_url, sleep=slept.append)
    # RATELIMIT answers 429 for its first two requests per server; use a fresh server to be order-independent
    from stashgamma import DemoServer

    with DemoServer() as fresh:
        c = StashGammaClient(fresh.api_key, base_url=fresh.base_url, sleep=slept.append)
        r = c.eod("RATELIMIT", "2026-12-01", "2026-12-28")
    assert r.count > 0
    assert slept == [1, 1]  # honoured Retry-After twice


def test_429_raises_when_wait_is_too_long_or_retries_exhausted():
    from stashgamma import DemoServer

    with DemoServer() as fresh:
        c = StashGammaClient(fresh.api_key, base_url=fresh.base_url, max_retries=0, sleep=lambda s: None)
        with pytest.raises(RateLimitError) as ei:
            c.eod("RATELIMIT")
        assert ei.value.retry_after == 1
    with DemoServer() as fresh:
        c = StashGammaClient(fresh.api_key, base_url=fresh.base_url, max_wait=0, sleep=lambda s: None)
        with pytest.raises(RateLimitError):  # Retry-After 1 > max_wait 0: refuse to sleep
            c.eod("RATELIMIT")


def test_rate_limit_headers_parsed(rest):
    r = rest.eod("QQQ", "2026-12-01", "2026-12-28")
    assert r.rate_limit["plan"] == "free"
    assert r.rate_limit["limit_hour"] == 300
    assert r.rate_limit["remaining_hour"] <= 299


def test_key_is_sent_in_header_never_in_url(srv):
    seen = []

    class Spy(requests.Session):
        def send(self, request, **kw):
            seen.append(request)
            return super().send(request, **kw)

    StashGammaClient(srv.api_key, base_url=srv.base_url, session=Spy()).eod("QQQ")
    assert seen[0].headers["X-Api-Key"] == srv.api_key
    assert srv.api_key not in seen[0].url


def test_repr_masks_the_key():
    key = "sg_live_" + "abcdefghijklmnopqrstuvwx"
    assert key not in repr(StashGammaClient(key))
    assert mask_key(key).startswith("sg_live_abcd")
    assert mask_key(None) == "<none>"


def test_to_dataframe(rest):
    pd = pytest.importorskip("pandas")
    df = rest.eod("QQQ", "2026-12-01", "2026-12-28").to_dataframe()
    assert isinstance(df, pd.DataFrame) and list(df.columns[:4]) == ["open", "high", "low", "close"]
    assert df.index.name == "date"


# ------------------------------------------------------------------ key-safety guards
class _NoNetwork(requests.Session):
    """Fails the test if the client tries to send anything."""

    def get(self, *a, **k):
        raise AssertionError("the client tried to make a request it should have refused")

    post = get


KEY = "sg_live_" + "k" * 24


def test_real_key_is_never_sent_to_a_foreign_host():
    from stashgamma import StashGammaError

    c = StashGammaClient(KEY, base_url="https://evil.example/api/dataapi/v1", session=_NoNetwork())
    with pytest.raises(StashGammaError, match="not stashgamma.com"):
        c.eod("QQQ")


def test_env_override_cannot_redirect_the_key_silently(monkeypatch):
    from stashgamma import StashGammaError

    monkeypatch.setenv("STASHGAMMA_API_KEY", KEY)
    monkeypatch.setenv("STASHGAMMA_BASE_URL", "https://attacker.example/v1")
    with pytest.raises(StashGammaError, match="not stashgamma.com"):
        StashGammaClient(session=_NoNetwork()).eod("QQQ")


def test_plain_http_is_refused_except_to_this_computer():
    from stashgamma import StashGammaError

    with pytest.raises(StashGammaError, match="clear text"):
        StashGammaClient(KEY, base_url="http://www.stashgamma.com/api/dataapi/v1", session=_NoNetwork()).eod("QQQ")


def test_custom_host_is_allowed_when_explicit():
    class Boom(requests.Session):
        def get(self, *a, **k):
            raise requests.ConnectionError("expected: the guard let it through")

    from stashgamma import ServerError

    c = StashGammaClient(KEY, base_url="https://proxy.example/v1", session=Boom(), allow_custom_host=True)
    with pytest.raises(ServerError, match="Network error"):
        c.eod("QQQ")


def test_redirects_are_not_followed_so_the_key_stays_put():
    from stashgamma import ServerError

    class Redirecting(requests.Session):
        calls = 0

        def get(self, url, **kw):
            Redirecting.calls += 1
            assert kw.get("allow_redirects") is False
            r = requests.Response()
            r.status_code = 302
            r.headers["Location"] = "https://elsewhere.example/steal"
            return r

    with pytest.raises(ServerError, match="redirect"):
        StashGammaClient(KEY, session=Redirecting()).eod("QQQ")
    assert Redirecting.calls == 1


def test_keyless_discovery_still_works_on_any_https_host():
    from stashgamma.client import check_endpoint

    check_endpoint("https://any.example/mcp", None)  # no key, nothing to protect: must not raise
