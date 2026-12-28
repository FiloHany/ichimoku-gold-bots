"""
Kijun-sen trailing stop — pure function, shared by the live engine and the
backtest engine so trailing behavior can never silently diverge between them.
Ratchet only: the stop moves in the trade's favor or not at all, never back.
"""
from __future__ import annotations
from domain.trade_intent import Direction


def next_trailing_sl(direction: Direction, current_sl: float, kijun: float) -> float | None:
    """Returns the new SL if trailing to Kijun-sen would be MORE favorable than
    the current stop, else None (no change — including when Kijun has moved
    against the trade, which must never loosen the stop)."""
    if direction == Direction.LONG:
        return kijun if kijun > current_sl else None
    return kijun if kijun < current_sl else None
