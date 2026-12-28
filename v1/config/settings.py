"""
Live operating numbers for the Ichimoku M1 system.

Separate project, separate account risk — nothing here is shared with
news_trading_system/ on purpose, even though both point at the same MT5 terminal.
"""
from __future__ import annotations
from dataclasses import dataclass
import os


@dataclass(frozen=True)
class IchimokuConfig:
    tenkan_period: int = 9
    kijun_period: int = 26
    senkou_b_period: int = 52
    # Standard Ichimoku displacement — cloud projected forward, Chikou projected back.
    displacement: int = 26
    # Require full triple confirmation (TK cross direction + price vs cloud +
    # Chikou vs price-26-bars-ago) before proposing a trade — a bare TK cross alone
    # whipsaws constantly on M1; this is deliberately the stricter, slower filter.
    require_chikou_confirmation: bool = True
    require_cloud_confirmation: bool = True


@dataclass(frozen=True)
class RiskConfig:
    # Kill-switch/loss-cap hyperparameters live in config/kill_switch.py, and
    # volume/sizing hyperparameters in config/volume.py — both imported from
    # there, not duplicated here, so there is exactly one place to edit each.
    max_spread_pips_to_enter: float = 100.0
    max_concurrent_positions: int = 1
    min_equity_to_trade: float = 200.0
    # SL is set at Kijun-sen distance, but never tighter than this many ATR
    # multiples — a flat Kijun right at price would otherwise produce a near-zero
    # stop and a wildly oversized position.
    min_sl_atr_mult: float = 0.8
    max_sl_atr_mult: float = 4.0
    reward_risk_ratio: float = 2.0

    # --- Scalper mode (added 2026-12-14, OFF 2026-12-18, back ON 2026-12-22) -
    # Only small-target signals are traded: a signal whose 2R target is over
    # max_tp_pips is skipped; the rest keep v1's own Kijun/ATR stop and target.
    # Lots stay fixed at 0.01 (config/volume.py).
    # The largest take-profit the system will trade, in pips (1 pip = $0.10 of
    # gold price, so 100 pips = a $10 move = $1.00 at 0.01 lots).
    # None switches scalper mode off and restores the original behavior exactly.
    max_tp_pips: float | None = 100.0
    # What happens to a signal whose normal 2R target is bigger than max_tp_pips:
    #   "skip" — not traded at all; only signals that already fit are taken, with
    #            v1's own SL and TP untouched. (default)
    #   "cap"  — traded anyway with TP cut to max_tp_pips and SL to
    #            max_tp_pips / reward_risk_ratio (50 pips at 2R).
    # 15-month M1 backtest (Sep 2025 - Dec 2026, spread + swap charged, 0.01 lots):
    #   no limit -$796 (max DD 16%) | skip -$667 (DD 7.9%) | cap -$2,147 (DD 22%)
    scalp_mode: str = "skip"


@dataclass(frozen=True)
class ExecutionConfig:
    symbol_candidates: tuple[str, ...] = ("XAUUSD", "XAUUSD.a", "XAUUSD.raw", "GOLD", "GOLDm")
    magic_number: int = 772001
    timeframe: str = "M1"
    atr_lookback_bars: int = 14
    # One evaluation per newly CLOSED bar, never the forming one — polled at this
    # cadence and only acts when a new bar's timestamp has actually advanced.
    poll_interval_seconds: int = 5


RISK = RiskConfig()
EXECUTION = ExecutionConfig()
ICHIMOKU = IchimokuConfig()
UI_HOST = os.environ.get("UI_HOST", "127.0.0.1")
UI_PORT = int(os.environ.get("UI_PORT", "8788"))
