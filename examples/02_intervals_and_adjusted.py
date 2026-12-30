"""02 - Weekly/monthly/quarterly/yearly candles and dividend-adjusted prices.

Bars above daily are built from the daily bars INSIDE your date range, so an edge week or month can be
partial: look at `days`, `start` and `end`. adjusted=True returns dividend-adjusted prices (volume is not
adjusted) and says so in `price_basis`.
"""
from stashgamma import session

with session() as s:
    print(f"mode: {s.mode}")
    for interval in ("weekly", "monthly", "quarterly", "yearly"):
        r = s.rest.eod("SPY", "2025-01-01", "2026-12-28", interval=interval)
        last = r.bars[-1]
        print(f"{interval:<9} {r.count:>3} bars | last: {last['date']:<9} days={last['days']:<3} close={last['close']}")

    raw = s.rest.eod("SPY", "2020-01-02", "2020-01-10")
    adj = s.rest.eod("SPY", "2020-01-02", "2020-01-10", adjusted=True)
    print(f"\nraw close {raw.bars[0]['close']}  vs  adjusted close {adj.bars[0]['close']}  ({adj.price_basis})")
    print("Pick ONE basis per study; mixing them silently shifts every return.")
