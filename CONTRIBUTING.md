# Contributing

```bash
pip install -e ".[dev]"
python -m pytest -q                                   # offline, no key
STASHGAMMA_LIVE=1 python -m pytest tests/test_live_keyless.py   # optional: keyless check of the real server
python -m stashgamma demo > docs/demo-output.txt      # regenerate the tour transcript if you change it
```

Rules that keep this repo honest:

1. **Offline tests only** in the default run. Anything that touches the live service is behind `STASHGAMMA_LIVE=1` and needs no key.
2. **No real keys, no real tax documents, no real emails.** The hygiene test enforces the first and last.
3. **Synthetic data stays labelled.** The demo server sets `X-StashGamma-Demo: synthetic`; do not make it look real.
4. **Do not claim more than StashGamma's own copy does.** Nothing that promises an audit outcome or tax-authority acceptance, and nothing that reads as tax or investment advice. `tests/test_repo_hygiene.py` keeps a list of banned phrases.
5. **No disk cache.** API output has a retention limit in the Terms; if you add persistence it needs a hard expiry of at most 120 days and a test.
6. When the live tool menu changes, update `src/stashgamma/data/` and the table in `mcp/README.md` together.
