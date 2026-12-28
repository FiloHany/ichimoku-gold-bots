"""Risk gate: the single choke point every TradeIntent must pass through before
execution. Nothing downstream talks to the broker without approval here."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import timedelta, datetime, timezone
from domain.trade_intent import TradeIntent
from config.settings import RiskConfig, SessionFilterConfig
from config.kill_switch import KillSwitchConfig
from config.volume import VolumeConfig


@dataclass(frozen=True)
class AccountState:
    equity: float
    balance: float
    open_positions: int
    daily_pnl_pct: float
    weekly_pnl_pct: float
    consecutive_losses: int
    # Needed for the kill switch's "cooldown" reset mode — None if there is no
    # losing streak in progress, or if it can't be determined (treated as "not
    # enough time has passed", the conservative choice).
    time_since_last_loss: timedelta | None = None


@dataclass(frozen=True)
class RiskDecision:
    approved: bool
    reason: str
    # Exactly one of these is set when approved — which one depends on
    # VolumeConfig.mode and the trigger, decided inside RiskGate.evaluate()
    # rather than left for the execution layer to re-derive.
    sizing_mode: str = "dynamic"            # "dynamic" | "static"
    risk_amount: float | None = None        # dollars, when sizing_mode == "dynamic"
    static_lots: float | None = None        # lots, when sizing_mode == "static"


class RiskGate:
    def __init__(self, cfg: RiskConfig, kill_switch_cfg: KillSwitchConfig | None = None,
                 volume_cfg: VolumeConfig | None = None, session_cfg: SessionFilterConfig | None = None):
        self.cfg = cfg
        from config.kill_switch import KILL_SWITCH
        from config.volume import VOLUME
        from config.settings import SESSION_FILTER
        self.kill_switch_cfg = kill_switch_cfg or KILL_SWITCH
        self.volume_cfg = volume_cfg or VOLUME
        self.session_cfg = session_cfg or SESSION_FILTER

    def evaluate(self, intent: TradeIntent, spread_pips: float, account: AccountState,
                 now: datetime | None = None) -> RiskDecision:
        if account.equity < self.cfg.min_equity_to_trade:
            return RiskDecision(False, f"equity {account.equity:.2f} below minimum {self.cfg.min_equity_to_trade:.2f}")

        # Data-driven session filter: 11:00 and 15:00-16:00 UTC were the
        # clearly worst-performing hours in the real 3-year/487-trade backtest
        # (17-33% win rates vs a 37.6% overall average) — most likely NY/London
        # session-open volatility spikes faking out the triple confirmation.
        sf = self.session_cfg
        if sf.enabled:
            check_time = now or datetime.now(timezone.utc)
            if check_time.hour in sf.excluded_hours_utc:
                return RiskDecision(False, f"session filter: {check_time.hour:02d}:00 UTC is an excluded hour")

        ks = self.kill_switch_cfg
        if ks.enabled and account.consecutive_losses >= ks.consecutive_losses_threshold:
            if ks.reset_mode == "cooldown":
                elapsed_ok = (
                    account.time_since_last_loss is not None
                    and account.time_since_last_loss >= timedelta(minutes=ks.cooldown_minutes)
                )
                if not elapsed_ok:
                    return RiskDecision(
                        False,
                        f"kill switch active ({account.consecutive_losses} losses) — "
                        f"cooldown ({ks.cooldown_minutes}min) not yet elapsed",
                    )
                # else: cooldown has elapsed — fall through, kill switch releases.
            else:
                return RiskDecision(
                    False,
                    f"kill switch active ({account.consecutive_losses} losses) — "
                    f"reset_mode='none', requires manual reset",
                )

        if ks.daily_loss_cap_enabled and account.daily_pnl_pct <= -ks.max_daily_loss_pct:
            return RiskDecision(False, f"daily loss cap hit ({account.daily_pnl_pct:.2f}%)")

        if ks.weekly_loss_cap_enabled and account.weekly_pnl_pct <= -ks.max_weekly_loss_pct:
            return RiskDecision(False, f"weekly loss cap hit ({account.weekly_pnl_pct:.2f}%)")

        if account.open_positions >= self.cfg.max_concurrent_positions:
            return RiskDecision(False, "max concurrent positions reached")

        if spread_pips > self.cfg.max_spread_pips_to_enter:
            return RiskDecision(False, f"spread too wide: {spread_pips:.1f} pips (cap {self.cfg.max_spread_pips_to_enter})")

        if intent.sl_pips <= 0:
            return RiskDecision(False, "invalid intent: sl_pips must be positive")

        vol = self.volume_cfg
        use_static = vol.mode == "static"
        trigger_fired = vol.trigger_enabled and account.consecutive_losses >= vol.trigger_after_consecutive_losses
        if trigger_fired:
            return RiskDecision(True, "approved (volume trigger: downsized after losing streak)",
                                 sizing_mode="static", static_lots=vol.trigger_static_lots)
        if use_static:
            return RiskDecision(True, "approved", sizing_mode="static", static_lots=vol.static_lots)

        risk_amount = account.equity * (vol.risk_pct_per_trade / 100.0)
        return RiskDecision(True, "approved", sizing_mode="dynamic", risk_amount=risk_amount)
