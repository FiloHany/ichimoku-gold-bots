"""
Resamples a closed-bar series into a coarser timeframe by aggregating N
consecutive bars — e.g. 4 M15 bars -> 1 H1 bar. Used for multi-timeframe
Ichimoku confirmation WITHOUT a second MT5 fetch: live and backtest both
derive the higher timeframe from the exact same bars the lower-timeframe
signal is computed from, so the two can never silently disagree about what
"H1" means the way two independently-fetched series could.

Caveat, stated plainly: chunks are grouped from wherever the input array
starts, not aligned to real calendar hour boundaries — this is a self-
consistent INTERNAL trend read, not literally the broker's own H1 candles.
That's fine for a yes/no "does the bigger trend agree" filter, which is all
it's used for; it would not be fine if this were ever shown to a user as
if it were the real H1 chart.
"""
from __future__ import annotations


def resample_bars(bars: list, factor: int) -> list[dict]:
    """Groups `bars` (chronological, oldest first) into chunks of `factor` and
    emits one aggregated OHLC dict per FULLY COMPLETE chunk. A trailing partial
    chunk (fewer than `factor` bars left over) is dropped — emitting it would
    mean the "higher timeframe" bar is still actually open, which defeats the
    whole point of only ever looking at closed bars."""
    if factor <= 1:
        return [
            {"time": b["time"], "open": b["open"], "high": b["high"], "low": b["low"], "close": b["close"]}
            for b in bars
        ]

    out = []
    n_complete_chunks = len(bars) // factor
    for c in range(n_complete_chunks):
        chunk = bars[c * factor: (c + 1) * factor]
        out.append({
            "time": chunk[0]["time"],
            "open": float(chunk[0]["open"]),
            "high": max(float(b["high"]) for b in chunk),
            "low": min(float(b["low"]) for b in chunk),
            "close": float(chunk[-1]["close"]),
        })
    return out
