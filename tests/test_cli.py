import json

from stashgamma.cli import main


def test_eod_json_demo(capsys):
    assert main(["eod", "QQQ", "--from", "2026-12-01", "--to", "2026-12-28", "--format", "json", "--demo"]) == 0
    out = capsys.readouterr().out
    body = json.loads(out)
    assert body["symbol"] == "QQQ" and body["count"] == len(body["bars"])


def test_eod_csv_goes_to_stdout_only(capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["eod", "QQQ", "--from", "2026-12-01", "--to", "2026-12-28", "--format", "csv", "--demo"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "date,open,high,low,close,volume"
    assert list(tmp_path.iterdir()) == []  # the CLI never writes data files: retention is the caller's call


def test_eod_without_key_or_demo_explains_itself(capsys, monkeypatch):
    monkeypatch.setattr("stashgamma.cli.session", lambda force_demo=False: __import__("contextlib").nullcontext(
        __import__("types").SimpleNamespace(demo=False, rest=__import__("stashgamma").StashGammaClient(base_url="http://127.0.0.1:9"))))
    assert main(["eod", "QQQ"]) == 2
    assert "STASHGAMMA_API_KEY" in capsys.readouterr().err


def test_mcp_tools_read_only(capsys):
    assert main(["mcp", "tools", "--read-only", "--demo"]) == 0
    out = capsys.readouterr().out
    assert "get_eod_data" in out and "clear_portfolio" not in out


def test_mcp_call_blocks_writes(capsys):
    assert main(["mcp", "call", "clear_portfolio", "--args", '{"confirm":true}', "--demo"]) == 2
    assert "blocked" in capsys.readouterr().err


def test_tax_preview(capsys, sample_csv, tmp_path):
    f = tmp_path / "x.csv"
    f.write_text(sample_csv, encoding="utf-8")
    assert main(["tax", "preview", str(f)]) == 0
    assert "not tax advice" in capsys.readouterr().out


def test_tax_preview_missing_file(capsys):
    assert main(["tax", "preview", "nope.csv"]) == 2


def test_the_tour_covers_every_component(capsys):
    assert main(["demo"]) == 0
    out = capsys.readouterr().out
    for marker in ("1. REST", "2. REST", "3. REST", "4. REST", "5. REST", "6. MCP", "7. MCP", "8. MCP", "9. Tax Center", "WriteToolBlocked", "RateLimitError"):
        assert marker in out
