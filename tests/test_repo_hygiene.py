"""A public repo must not carry keys, personal addresses, or claims StashGamma's own copy rules forbid."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", ".venv", "__pycache__", "node_modules", ".pytest_cache", "stashgamma_client.egg-info"}
TEXT_EXT = {".py", ".md", ".json", ".yml", ".yaml", ".txt", ".toml", ".mjs", ".js", ".csv", ".ofx", ".example", ".gitignore"}

SECRET_PATTERNS = {
    "stashgamma live key": re.compile(r"sg_live_[A-Za-z0-9_-]{16,}"),
    "stripe secret": re.compile(r"\bsk_(live|test)_[A-Za-z0-9]{8,}"),
    "stripe webhook": re.compile(r"\bwhsec_[A-Za-z0-9]{8,}"),
    "aws access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
# claims the StashGamma tax pages deliberately never make (see their copy guard test)
BANNED_PHRASES = ("audit-proof", "irs-accepted", "irs approved", "guaranteed accurate", "free tax filing", "free e-file", "tradelog")


def _files():
    for p in ROOT.rglob("*"):
        if p.is_file() and not set(p.relative_to(ROOT).parts) & SKIP_DIRS and (p.suffix in TEXT_EXT or p.name in {".env.example", ".gitignore"}):
            yield p


def test_no_secrets_committed():
    hits = []
    for p in _files():
        text = p.read_text(encoding="utf-8", errors="ignore")
        for label, rx in SECRET_PATTERNS.items():
            if rx.search(text):
                hits.append(f"{p.relative_to(ROOT)}: {label}")
    assert not hits, hits


def test_no_banned_claims_in_docs():
    hits = []
    for p in _files():
        if p.name == "test_repo_hygiene.py" or p.suffix not in {".md", ".py", ".json", ".mjs"}:
            continue
        low = p.read_text(encoding="utf-8", errors="ignore").lower()
        hits += [f"{p.relative_to(ROOT)}: {b}" for b in BANNED_PHRASES if b in low]
    assert not hits, hits


def test_env_file_is_ignored_and_example_has_no_value():
    assert ".env" in (ROOT / ".gitignore").read_text()
    for line in (ROOT / ".env.example").read_text().splitlines():
        if line.startswith("STASHGAMMA_API_KEY"):
            assert line.split("=", 1)[1].strip() == ""


def test_no_personal_email_addresses():
    rx = re.compile(r"[A-Za-z0-9._%+-]+@(?!example\.(com|org)\b)[A-Za-z0-9.-]+\.[a-z]{2,}")
    hits = [f"{p.relative_to(ROOT)}: {m.group(0)}" for p in _files() if p.suffix != ".ofx" for m in rx.finditer(p.read_text(encoding="utf-8", errors="ignore"))]
    assert not hits, hits
