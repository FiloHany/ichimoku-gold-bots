"""
Position-sizing (volume/lot) hyperparameters — isolated from the rest of risk
config so sizing behavior can be tuned on its own.
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class VolumeConfig:
    # v2 now runs on account 0 (MetaQuotes-Demo), which accepts the
    # standard 0.01 minimum — the earlier 1.0-lot floor here was specific to
    # a different, real-money broker that enforced that as its own minimum
    # tradeable volume; it no longer applies now that the account has changed.
    # execution/mt5_client_impl.py still takes max(this value, the broker's
    # own live volume_min) at order time, so the broker's real minimum always
    # wins regardless of what's configured here.
    #
    # Baseline sizing mode:
    #   "dynamic" — lot size derived from account equity x risk_pct_per_trade,
    #               divided by the SL distance.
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
