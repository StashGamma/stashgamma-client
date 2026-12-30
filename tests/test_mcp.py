import json
from importlib import resources

import pytest
import requests

from stashgamma import AuthError, McpClient, McpError, McpToolError, WriteToolBlocked
from stashgamma.mcp import _parse_body, is_read_only


def test_initialize_works_without_a_key(srv):
    m = McpClient(url=srv.mcp_url)  # no key
    info = m.initialize()
    assert info["serverInfo"]["name"] == "stashgamma-demo"
    assert m.demo is True


def test_tool_list_is_the_live_menu_and_needs_no_key(srv):
    tools = McpClient(url=srv.mcp_url).list_tools()
    snap = json.loads(resources.files("stashgamma").joinpath("data/mcp-tools-live-2026-12-29.json").read_text("utf-8"))
    assert [t["name"] for t in tools] == [t["name"] for t in snap["tools"]]
    assert len(tools) == 10


def test_read_only_filter_hides_every_write_tool(mcp):
    ro = {t["name"] for t in mcp.list_tools(read_only=True)}
    assert {"get_eod_data", "get_latest_quote", "get_api_usage"} <= ro
    assert not ro & {"add_portfolio_position", "import_portfolio_csv", "remove_portfolio_position", "clear_portfolio"}


def test_snapshot_marks_exactly_four_tools_as_writes():
    snap = json.loads(resources.files("stashgamma").joinpath("data/mcp-tools-live-2026-12-29.json").read_text("utf-8"))
    writes = sorted(t["name"] for t in snap["tools"] if not is_read_only(t))
    assert writes == ["add_portfolio_position", "clear_portfolio", "import_portfolio_csv", "remove_portfolio_position"]


def test_call_get_eod_data_matches_rest(mcp, rest):
    via_mcp = mcp.call_tool("get_eod_data", {"symbol": "QQQ", "from": "2026-12-01", "to": "2026-12-28"})
    via_rest = rest.eod("QQQ", "2026-12-01", "2026-12-28")
    assert via_mcp["bars"] == via_rest.bars


def test_latest_quote_and_usage(mcp):
    q = mcp.call_tool("get_latest_quote", {"symbol": "QQQ"})
    assert q["symbol"] == "QQQ" and "change_percent" in q
    u = mcp.usage()
    assert u["plan"] == "free" and u["limits"]["hour"] == 300


def test_tool_errors_raise_mcp_tool_error(mcp):
    with pytest.raises(McpToolError, match="No EOD data"):
        mcp.call_tool("get_eod_data", {"symbol": "ZZZZ"})


def test_write_tools_are_blocked_by_default(mcp):
    with pytest.raises(WriteToolBlocked):
        mcp.call_tool("clear_portfolio", {"confirm": True})
    with pytest.raises(WriteToolBlocked):
        mcp.call_tool("add_portfolio_position", {"symbol": "QQQ", "quantity": 1})


def test_allow_writes_gets_through_the_client_guard(srv):
    m = McpClient(srv.api_key, url=srv.mcp_url, allow_writes=True)
    # the guard is open; the demo server then declines to simulate it, which surfaces as a tool error
    with pytest.raises(McpToolError, match="does not simulate"):
        m.call_tool("clear_portfolio", {"confirm": True})


def test_unknown_tool_is_a_clear_error(mcp):
    with pytest.raises(McpError, match="Unknown tool"):
        mcp.call_tool("not_a_tool")


def test_calls_need_a_key(srv):
    with pytest.raises(AuthError):
        McpClient(url=srv.mcp_url).call_tool("get_eod_data", {"symbol": "QQQ"})


def test_key_travels_in_header_only(srv):
    seen = []

    class Spy(requests.Session):
        def send(self, request, **kw):
            seen.append(request)
            return super().send(request, **kw)

    McpClient(srv.api_key, url=srv.mcp_url, session=Spy()).call_tool("get_api_usage")
    assert all(srv.api_key not in r.url for r in seen)
    assert seen[-1].headers["X-Api-Key"] == srv.api_key


def test_parse_body_accepts_json_and_single_event_sse():
    class R:
        def __init__(self, ctype, text):
            self.headers, self.text = {"Content-Type": ctype}, text

    assert _parse_body(R("application/json", '{"a":1}')) == {"a": 1}
    assert _parse_body(R("text/event-stream", 'event: message\ndata: {"a":2}\n\n')) == {"a": 2}


def test_get_on_the_endpoint_is_405(srv):
    assert requests.get(srv.mcp_url, timeout=5).status_code == 405


def test_mcp_key_is_never_sent_to_a_foreign_host_or_over_http():
    from stashgamma import StashGammaError

    class NoNet(requests.Session):
        def post(self, *a, **k):
            raise AssertionError("request should have been refused")

    key = "sg_live_" + "k" * 24
    with pytest.raises(StashGammaError, match="not stashgamma.com"):
        McpClient(key, url="https://evil.example/mcp", session=NoNet()).list_tools()
    with pytest.raises(StashGammaError, match="clear text"):
        McpClient(key, url="http://www.stashgamma.com/api/dataapi/mcp", session=NoNet()).list_tools()


def test_mcp_does_not_follow_redirects():
    from stashgamma import ServerError

    class Redirecting(requests.Session):
        def post(self, url, **kw):
            assert kw.get("allow_redirects") is False
            r = requests.Response()
            r.status_code = 307
            return r

    with pytest.raises(ServerError, match="redirect"):
        McpClient("sg_live_" + "k" * 24, session=Redirecting()).initialize()
