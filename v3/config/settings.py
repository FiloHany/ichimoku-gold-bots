"""
Live operating numbers for the Ichimoku v3 system — v1's strategy on M5.

v3 is a copy of v1 (ichimoku_trading_system/) with one deliberate change:
every decision is made on closed 5-minute bars instead of 1-minute bars.
The Ichimoku periods (9/26/52/26), the triple confirmation, the Kijun-based
SL, the 2R target and every risk number are v1's, unchanged — so any
difference in results comes from the timeframe alone.

On M5 the same periods cover 5x more time: Tenkan 9 bars = 45 min,
Kijun 26 bars = 2h10, Senkou B 52 bars = 4h20, and the ATR window
(14 bars) = 70 min, so stops and targets come out wider than v1's.

Separate project, separate magic number (772004; v1 = 772001, v2 = 772002,
another bot = 772003). Nothing here is imported from or shared with v1.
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
    # Require full triple confirmation (TK direction + price vs cloud +
    # Chikou vs price-26-bars-ago) before proposing a trade — same as v1.
    require_chikou_confirmation: bool = True
    require_cloud_confirmation: bool = True


@dataclass(frozen=True)
class RiskConfig:
    # Kill-switch/loss-cap hyperparameters live in config/kill_switch.py, and
    # volume/sizing hyperparameters in config/volume.py — both imported from
    # there, not duplicated here, so there is exactly one place to edit each.
    max_spread_pips_to_enter: float = 100.0
    # Counted per magic number (this system's own positions only), so v3 can
    # never be blocked by — or block — another system on the same account.
    max_concurrent_positions: int = 1
    min_equity_to_trade: float = 200.0
    # SL is set at Kijun-sen distance, but never tighter than this many ATR
    # multiples — a flat Kijun right at price would otherwise produce a near-zero
    # stop and a wildly oversized position.
    min_sl_atr_mult: float = 0.8
    max_sl_atr_mult: float = 4.0
    reward_risk_ratio: float = 2.0


@dataclass(frozen=True)
class ExecutionConfig:
    symbol_candidates: tuple[str, ...] = ("XAUUSD", "XAUUSD.a", "XAUUSD.raw", "GOLD", "GOLDm")
    magic_number: int = 772004
    timeframe: str = "M5"
    # "ATR" here is v1's definition: the high-low range of the last N closed
    # bars (14 x M5 = the last 70 minutes), not Wilder's average true range.
    atr_lookback_bars: int = 14
    # One evaluation per newly CLOSED bar, never the forming one — polled at this
    # cadence and only acts when a new bar's timestamp has actually advanced.
    poll_interval_seconds: int = 5


PIP_SIZE = 0.10  # XAUUSD: 1 pip = $0.10 of price

RISK = RiskConfig()
EXECUTION = ExecutionConfig()
ICHIMOKU = IchimokuConfig()
UI_HOST = os.environ.get("UI_HOST", "127.0.0.1")
UI_PORT = int(os.environ.get("UI_PORT", "8791"))
