"""Contract check against the REAL service, no API key needed. Skipped unless STASHGAMMA_LIVE=1.

    STASHGAMMA_LIVE=1 python -m pytest tests/test_live_keyless.py -v

CI runs it weekly. A failure means the server's tool menu or its safety annotations changed: update the
snapshot (src/stashgamma/data/) and the tables in mcp/README.md, then decide whether the change is wanted.
"""
import json
import os
from importlib import resources

import pytest

from stashgamma import AuthError, McpClient, StashGammaClient
from stashgamma.mcp import is_read_only

pytestmark = pytest.mark.skipif(os.environ.get("STASHGAMMA_LIVE") != "1", reason="set STASHGAMMA_LIVE=1 to call the live service")

SNAP = json.loads(resources.files("stashgamma").joinpath("data/mcp-tools-live-2026-12-29.json").read_text("utf-8"))


def test_handshake_and_tool_menu_without_a_key():
    m = McpClient()
    m.initialize()
    assert m.server_info["name"] == "stashgamma-dataapi"
    live = {t["name"]: t for t in m.list_tools()}
    for t in SNAP["tools"]:
        assert t["name"] in live, f"tool disappeared: {t['name']}"


def test_write_tools_are_still_annotated_as_writes():
    live = {t["name"]: t for t in McpClient().list_tools()}
    for name in ("add_portfolio_position", "import_portfolio_csv", "remove_portfolio_position", "clear_portfolio"):
        if name in live:
            assert not is_read_only(live[name]), f"{name} is no longer marked as a write tool: the client's safety guard would let it through"


def test_new_tools_are_reported_not_silently_trusted():
    live = {t["name"] for t in McpClient().list_tools()}
    known = {t["name"] for t in SNAP["tools"]}
    assert live - known == set(), f"new tools on the live server, review them: {sorted(live - known)}"


def test_wrong_key_is_an_auth_error_on_rest():
    with pytest.raises(AuthError):
        StashGammaClient("sg_live_" + "0" * 24).eod("QQQ", "2026-12-01", "2026-12-28")
