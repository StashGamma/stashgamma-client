# Security

## Reporting a problem in this repository

Please do not open a public issue for a security problem. Use **Security → Report a vulnerability** on this repository (a private advisory only the maintainers see).

For anything about the StashGamma service itself (your account, a key you think leaked): sign in at stashgamma.com, open Profile → Developer API, rotate the key, then contact StashGamma through the site.

## Using the client safely

**Your API key is powerful.** One key reaches the market-data tools *and* the MCP tools that add, import, remove and clear the positions in your StashGamma portfolio. This client blocks the write tools by default, but that guard lives in your code: anyone who obtains the key can call them directly. So:

- Treat the key like a password. Keep it in an environment variable or a secret manager, never in a repo, a screenshot or a chat.
- Chat-client config files (`claude_desktop_config.json` and similar) hold the key in plain text. Prefer the variants in `mcp/` that read an environment variable; where a client cannot, keep that file out of backups and cloud folders you share.
- If a key may have leaked, rotate it at once (Profile → Developer API). Use a separate key per tool or machine if you can, so one rotation does not break everything.
- Give agents the least they need: the deny list in `mcp/claude_code_settings.read-only.json` removes the four write tools.
- Tool results are data an AI model reads. A portfolio's free-text `notes` field or an imported CSV can contain text written to look like instructions. Do not let an agent with write tools act on such text without you confirming.

**What the client does to protect the key** (each is tested):

- Sent in the `X-Api-Key` header only, never in a URL (the service also accepts `/mcp/{key}` and `?key=`; do not use them, URLs end up in logs and proxies).
- Refuses plain `http://` except to this computer, and refuses to send a real key to any host other than `stashgamma.com` or this computer, so a typo or a poisoned `STASHGAMMA_BASE_URL` cannot hand your key to someone else. Override on purpose with `allow_custom_host=True` or `STASHGAMMA_ALLOW_CUSTOM_HOST=1`.
- Never follows redirects (the underlying HTTP library would forward the key header to the redirect target).
- `repr()` of the clients masks the key; nothing is logged.

**Local pieces**

- `python -m stashgamma demo-server` listens on `127.0.0.1` only. Its key (`sg_demo_...`) is public and worthless.
- `tax/walkthrough.mjs` starts a throwaway headless Chrome with a debugging port on `127.0.0.1` (random port, temporary profile) for the length of the run. Use it with the fictional sample. For your real 1099-B, use the Tax Center page directly in your own browser. Its output folder is git-ignored.
- The tax preflight reads one file you name and prints. It makes no network call and writes nothing.

## What this repository must never contain

API keys (`sg_live_...`), Stripe or AWS keys, `.env` files, real tax documents or account numbers, personal email addresses. `tests/test_repo_hygiene.py` fails the build on key-shaped strings and email addresses. If you commit a key by mistake: rotate it first, then remove it from history.
