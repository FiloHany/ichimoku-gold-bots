"""
TradeIntent is what the strategy produces and the risk gate consumes. The
strategy decides direction and the SL/TP distance in pips (derived from the
chart, e.g. Kijun-sen distance) — it never decides lot size; that is the risk
gate's job alone, scaled from account equity.
"""
from __future__ import annotations
from dataclasses import dataclass
from enum import Enum


class Direction(str, Enum):
    LONG = "long"
    SHORT = "short"


@dataclass(frozen=True)
class TradeIntent:
    direction: Direction
    sl_pips: float
    tp_pips: float
    reason: str
    size_hint: float = 1.0
