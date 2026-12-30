"""01 - REST quickstart: one call, daily bars.

    python examples/01_rest_quickstart.py                 # no key: runs against the local demo server
    STASHGAMMA_API_KEY=sg_live_... python examples/01_rest_quickstart.py QQQ 2026-07-01 2026-08-01
"""
import sys

from stashgamma import session

symbol = sys.argv[1] if len(sys.argv) > 1 else "QQQ"
date_from = sys.argv[2] if len(sys.argv) > 2 else "2026-12-01"
date_to = sys.argv[3] if len(sys.argv) > 3 else "2026-12-28"

with session() as s:
    print(f"mode: {s.mode}")
    res = s.rest.eod(symbol, date_from, date_to)
    print(f"{res.symbol}: {res.count} daily bars, {res.date_from} -> {res.date_to}")
    for bar in res.bars[:5]:
        print(" ", bar)
