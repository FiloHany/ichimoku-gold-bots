"""
Position-sizing (volume/lot) hyperparameters — isolated from the rest of risk
config so sizing behavior can be tuned on its own.
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class VolumeConfig:
    # Baseline sizing mode:
    #   "dynamic" — lot size derived from account equity x risk_pct_per_trade,
    #               divided by the SL distance (the only behavior this project
    #               had before this file existed).
    #   "static"  — always use `static_lots`, regardless of equity or SL
    #               distance — a fixed bet size every trade.
    mode: str = "static"
    risk_pct_per_trade: float = 0.20  # used when mode == "dynamic"
    static_lots: float = 0.01          # used when mode == "static"

    # Trigger: force static (minimum) volume after a losing streak, independent
    # of `mode` above — a "downsize after losses" safety behavior that applies
    # even while mode == "dynamic". Set trigger_enabled=False to turn this off
    # and let `mode` alone decide sizing.
    trigger_enabled: bool = True
    trigger_after_consecutive_losses: int = 2
    trigger_static_lots: float = 0.01

    min_lot: float = 0.01
    max_lot: float = 5.00


VOLUME = VolumeConfig()
