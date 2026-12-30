"""04 - Bars into pandas: moving averages and returns. Needs `pip install pandas`.

Nothing is written to disk. StashGamma's Terms (Section 7.5) limit how long API output may be kept, so
if you do save a file, delete or refresh it within that window. Your own models and statistics are yours.
"""
from stashgamma import session

with session() as s:
    print(f"mode: {s.mode}")
    df = s.rest.eod("QQQ", "2024-01-01", "2026-12-28").to_dataframe()
    df["sma20"] = df["close"].rolling(20).mean()
    df["sma50"] = df["close"].rolling(50).mean()
    df["ret1d"] = df["close"].pct_change()
    last = df.iloc[-1]
    state = "above" if last["close"] > last["sma50"] else "below"
    print(f"{len(df)} bars | last close {last['close']:.2f} is {state} its 50-day mean ({last['sma50']:.2f})")
    print(f"1-day return stdev: {df['ret1d'].std():.2%}   worst day: {df['ret1d'].min():.2%}")
    print(df[["close", "sma20", "sma50"]].tail(3).round(2))
