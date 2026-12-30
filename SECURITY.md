# Security

## Reporting a problem

Please do not open a public issue for a security problem. Use GitHub's **Report a vulnerability** (Security tab, private advisory) on this repository.

For anything about the StashGamma service itself (your account, a key you think leaked), sign in at stashgamma.com, open Profile → Developer API and rotate the key, then contact StashGamma through the site.

## What this repository must never contain

- API keys (`sg_live_...`), Stripe keys, AWS keys, or any `.env` file. A test (`tests/test_repo_hygiene.py`) fails the build if a key-shaped string appears.
- Real tax documents or real account numbers. The sample files are fictional.
- Personal email addresses.

If you committed a key by mistake: rotate it first, then remove it from history.

## Design choices that protect you

- The API key is sent in the `X-Api-Key` header only, never in a URL, and `repr()` of the clients masks it.
- MCP tools that change your StashGamma portfolio are blocked unless you pass `allow_writes=True`.
- The library stores no API data on disk.
