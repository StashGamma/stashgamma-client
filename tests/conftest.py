import os
from pathlib import Path

import pytest

from stashgamma import DemoServer, McpClient, StashGammaClient

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _no_real_key(monkeypatch):
    """Tests must never reach the live service, whatever is in the developer's environment."""
    monkeypatch.delenv("STASHGAMMA_API_KEY", raising=False)
    monkeypatch.delenv("STASHGAMMA_BASE_URL", raising=False)
    monkeypatch.delenv("STASHGAMMA_MCP_URL", raising=False)
    monkeypatch.delenv("STASHGAMMA_DEMO", raising=False)


@pytest.fixture(scope="session")
def srv():
    with DemoServer() as s:
        yield s


@pytest.fixture
def rest(srv):
    return StashGammaClient(srv.api_key, base_url=srv.base_url, sleep=lambda s: None)


@pytest.fixture
def mcp(srv):
    return McpClient(srv.api_key, url=srv.mcp_url)


@pytest.fixture
def sample_csv():
    return (ROOT / "tax" / "sample" / "tax-1099b-sample.csv").read_text(encoding="utf-8-sig")
