"""
Kill-switch and loss-cap hyperparameters — isolated from the rest of risk config
specifically so these can be tuned, or turned off, without touching anything else.

IMPORTANT, from the 3-year backtest: without a reset, the kill switch is
PERMANENT once triggered — that produced "25 days of real trading, then 1068
days of silence" in the M15/3-year run. reset_mode exists to fix that; it does
not change when the kill switch engages, only whether/how it ever lets go.
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class KillSwitchConfig:
    # Master off-switch for the consecutive-loss kill switch specifically.
    # Set False to disable it entirely — the daily/weekly caps below have their
    # own separate off-switches and are unaffected by this one.
    enabled: bool = True
    # v2: tightened back down from v1's 10 — a real 11-loss streak happened in
    # the 3-year backtest and barely tripped that threshold. This is only safe
    # to tighten because reset_mode="cooldown" below means a lower threshold no
    # longer risks the old permanent-lockout failure mode — it just means the
    # system pauses more readily and recovers on its own.
    consecutive_losses_threshold: int = 4

    # What un-blocks it once triggered:
    #   "none"     — never auto-resets. Stays blocked until a human clears it
    #                (e.g. restarts with a fresh journal, or edits this config).
    #                This was the only behavior before this file existed.
    #   "cooldown" — automatically allowed to trade again once `cooldown_minutes`
    #                has passed since the losing streak's last trade closed.
    reset_mode: str = "cooldown"
    cooldown_minutes: int = 240

    # Separate circuit breakers, same "stop trading" family — each with its own
    # off-switch, independent of the consecutive-loss kill switch above.
    daily_loss_cap_enabled: bool = True
    max_daily_loss_pct: float = 1.50
    weekly_loss_cap_enabled: bool = True
    max_weekly_loss_pct: float = 4.00


KILL_SWITCH = KillSwitchConfig()
