"""
v1's "ATR": the high-low range of the last `lookback` closed bars, in pips.

It is not Wilder's average true range — it is the full range the market
covered over the window (14 x M5 = the last 70 minutes). Kept exactly as v1
defines it so v3 differs from v1 only in timeframe. One function shared by the
live client, the dry run and the backtest, so all three size stops identically.
"""
from __future__ import annotations


def range_atr_pips(bars, lookback: int, pip_size: float) -> float | None:
    if lookback <= 0 or len(bars) < lookback:
        return None
    window = bars[-lookback:]
    hi = max(float(b["high"]) for b in window)
    lo = min(float(b["low"]) for b in window)
    return (hi - lo) / pip_size
