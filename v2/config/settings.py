"""
Live operating numbers for the Ichimoku M1 system — v2.

v2 adds, on top of v1, grounded directly in the real 487-trade/3-year M15
backtest's findings: a session filter (11:00 and 15:00-16:00 UTC were the
worst-performing hours), a cloud-thickness filter (skip compressed/weak
clouds — classic false-breakout zones), multi-timeframe alignment (require
a higher timeframe's trend to agree before entering), and a Kijun-sen
trailing stop instead of a fixed take-profit (this is a trend-following
system; a fixed 2:1 target caps the trend moves that are the whole point).

Separate project, separate account risk — nothing here is shared with
news_trading_system/ or ichimoku_trading_system/ (v1) on purpose, even
though all three point at the same MT5 terminal. magic_number is also
distinct from v1 so the two can never be confused in the account's own
position/deal history if both ever ran at once.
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

    # NEW in v2 — a thin/compressed cloud (Senkou A and B close together) is the
    # classic Ichimoku false-breakout zone: price punches through a weak cloud on
    # noise, triggers a trade, then reverts. Require the cloud to be at least this
    # many ATR multiples thick before trusting a breakout through it.
    require_cloud_thickness_confirmation: bool = True
    min_cloud_thickness_atr_mult: float = 0.25

    # NEW in v2 — require a higher timeframe's trend to agree before entering, so
    # a lower-timeframe signal can't fire directly against the larger trend.
    # Implemented by resampling the SAME bar series (not a second data fetch) —
    # see domain/resample.py — so live and backtest can never see it differently.
    require_mtf_alignment: bool = True
    mtf_resample_factor: int = 4  # M15 x4 = H1; set to 60 if ever run on M1 instead

    # NEW in v2 — trail the stop behind Kijun-sen instead of a fixed take-profit.
    # This system is trend-following; capping every winner at a fixed 2:1 target
    # undersells the genuine trend moves that are the whole point of the triple
    # confirmation filter, while a bad trade still eats the full stop either way.
    use_kijun_trailing_stop: bool = True


@dataclass(frozen=True)
class SessionFilterConfig:
    """NEW in v2, directly data-driven: the real 3-year/487-trade M15 backtest
    showed 11:00 UTC (17.4% win rate, 23 trades) and 15:00-16:00 UTC (NY cash
    open — 32-33% win rate, -$587 combined across 91 trades) as the clearly
    worst-performing windows, likely from session-open volatility spikes
    faking out the triple-confirmation filter. Not a guess — read directly off
    that backtest's hour-by-hour breakdown."""
    enabled: bool = True
    excluded_hours_utc: tuple[int, ...] = (11, 15, 16)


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
    # Only used as the INITIAL target before the Kijun trailing stop takes over
    # (use_kijun_trailing_stop=True) — once trailing is active this still bounds
    # the very first bar's placement, but the trade's real exit is the trail.
    reward_risk_ratio: float = 2.0


@dataclass(frozen=True)
class ExecutionConfig:
    symbol_candidates: tuple[str, ...] = ("XAUUSD", "XAUUSD.a", "XAUUSD.raw", "GOLD", "GOLDm")
    # Distinct from v1's 772001 — never confuse the two in position/deal history.
    magic_number: int = 772002
    timeframe: str = "M15"
    atr_lookback_bars: int = 14
    # One evaluation per newly CLOSED bar, never the forming one — polled at this
    # cadence and only acts when a new bar's timestamp has actually advanced.
    poll_interval_seconds: int = 15


RISK = RiskConfig()
EXECUTION = ExecutionConfig()
ICHIMOKU = IchimokuConfig()
SESSION_FILTER = SessionFilterConfig()
UI_HOST = os.environ.get("UI_HOST", "127.0.0.1")
UI_PORT = int(os.environ.get("UI_PORT", "8789"))
