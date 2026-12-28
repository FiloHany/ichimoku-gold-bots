from datetime import timedelta
from domain.trade_intent import TradeIntent, Direction
from risk.risk_gate import RiskGate, AccountState
from config.settings import RiskConfig
from config.kill_switch import KillSwitchConfig
from config.volume import VolumeConfig


def _intent(sl=20.0, tp=40.0):
    return TradeIntent(direction=Direction.LONG, sl_pips=sl, tp_pips=tp, reason="test")


def _account(**overrides):
    base = dict(equity=10_000, balance=10_000, open_positions=0,
                daily_pnl_pct=0.0, weekly_pnl_pct=0.0, consecutive_losses=0)
    base.update(overrides)
    return AccountState(**base)


# --- kill switch: trigger, disable, reset modes ---------------------------

def test_kill_switch_blocks_at_threshold():
    ks = KillSwitchConfig(enabled=True, consecutive_losses_threshold=3, reset_mode="none")
    gate = RiskGate(RiskConfig(), kill_switch_cfg=ks)
    decision = gate.evaluate(_intent(), 2.0, _account(consecutive_losses=3))
    assert decision.approved is False
    assert "kill switch" in decision.reason


def test_kill_switch_disabled_never_blocks():
    ks = KillSwitchConfig(enabled=False, consecutive_losses_threshold=3)
    gate = RiskGate(RiskConfig(), kill_switch_cfg=ks)
    decision = gate.evaluate(_intent(), 2.0, _account(consecutive_losses=50))
    assert decision.approved is True


def test_reset_mode_none_never_releases_even_with_time_passed():
    ks = KillSwitchConfig(enabled=True, consecutive_losses_threshold=3, reset_mode="none")
    gate = RiskGate(RiskConfig(), kill_switch_cfg=ks)
    decision = gate.evaluate(_intent(), 2.0, _account(
        consecutive_losses=3, time_since_last_loss=timedelta(days=365),
    ))
    assert decision.approved is False


def test_cooldown_blocks_before_elapsed_and_releases_after():
    ks = KillSwitchConfig(enabled=True, consecutive_losses_threshold=3,
                           reset_mode="cooldown", cooldown_minutes=60)
    gate = RiskGate(RiskConfig(), kill_switch_cfg=ks)

    still_blocked = gate.evaluate(_intent(), 2.0, _account(
        consecutive_losses=3, time_since_last_loss=timedelta(minutes=30),
    ))
    assert still_blocked.approved is False
    assert "cooldown" in still_blocked.reason

    released = gate.evaluate(_intent(), 2.0, _account(
        consecutive_losses=3, time_since_last_loss=timedelta(minutes=61),
    ))
    assert released.approved is True


def test_cooldown_with_no_time_since_last_loss_stays_blocked():
    # Conservative default: unknown elapsed time is treated as "not enough".
    ks = KillSwitchConfig(enabled=True, consecutive_losses_threshold=3, reset_mode="cooldown")
    gate = RiskGate(RiskConfig(), kill_switch_cfg=ks)
    decision = gate.evaluate(_intent(), 2.0, _account(consecutive_losses=3, time_since_last_loss=None))
    assert decision.approved is False


# --- daily/weekly caps: enabled/disabled independently ---------------------

def test_daily_cap_blocks_when_enabled():
    ks = KillSwitchConfig(daily_loss_cap_enabled=True, max_daily_loss_pct=1.0)
    gate = RiskGate(RiskConfig(), kill_switch_cfg=ks)
    decision = gate.evaluate(_intent(), 2.0, _account(daily_pnl_pct=-1.5))
    assert decision.approved is False


def test_daily_cap_ignored_when_disabled():
    ks = KillSwitchConfig(daily_loss_cap_enabled=False, max_daily_loss_pct=1.0)
    gate = RiskGate(RiskConfig(), kill_switch_cfg=ks)
    decision = gate.evaluate(_intent(), 2.0, _account(daily_pnl_pct=-50.0))
    assert decision.approved is True


def test_weekly_cap_blocks_when_enabled():
    ks = KillSwitchConfig(weekly_loss_cap_enabled=True, max_weekly_loss_pct=4.0)
    gate = RiskGate(RiskConfig(), kill_switch_cfg=ks)
    decision = gate.evaluate(_intent(), 2.0, _account(weekly_pnl_pct=-5.0))
    assert decision.approved is False


# --- spread / concurrency / equity floor still enforced from RiskConfig ----

def test_wide_spread_blocks():
    gate = RiskGate(RiskConfig(max_spread_pips_to_enter=10.0))
    decision = gate.evaluate(_intent(), 25.0, _account())
    assert decision.approved is False


def test_max_concurrent_positions_blocks():
    gate = RiskGate(RiskConfig(max_concurrent_positions=1))
    decision = gate.evaluate(_intent(), 2.0, _account(open_positions=1))
    assert decision.approved is False


# --- volume: dynamic (default), static mode, and the loss-streak trigger ---

def test_dynamic_mode_returns_risk_amount():
    vol = VolumeConfig(mode="dynamic", risk_pct_per_trade=0.5, trigger_enabled=False)
    gate = RiskGate(RiskConfig(), volume_cfg=vol)
    decision = gate.evaluate(_intent(), 2.0, _account(equity=10_000))
    assert decision.approved is True
    assert decision.sizing_mode == "dynamic"
    assert decision.risk_amount == 50.0  # 0.5% of 10,000
    assert decision.static_lots is None


def test_static_mode_returns_fixed_lots():
    vol = VolumeConfig(mode="static", static_lots=0.05, trigger_enabled=False)
    gate = RiskGate(RiskConfig(), volume_cfg=vol)
    decision = gate.evaluate(_intent(), 2.0, _account())
    assert decision.approved is True
    assert decision.sizing_mode == "static"
    assert decision.static_lots == 0.05
    assert decision.risk_amount is None


def test_trigger_forces_static_after_losing_streak_even_in_dynamic_mode():
    vol = VolumeConfig(mode="dynamic", trigger_enabled=True,
                        trigger_after_consecutive_losses=2, trigger_static_lots=0.01)
    gate = RiskGate(RiskConfig(), volume_cfg=vol)
    decision = gate.evaluate(_intent(), 2.0, _account(consecutive_losses=2))
    assert decision.approved is True
    assert decision.sizing_mode == "static"
    assert decision.static_lots == 0.01


def test_trigger_disabled_keeps_dynamic_sizing_regardless_of_losses():
    vol = VolumeConfig(mode="dynamic", trigger_enabled=False, trigger_after_consecutive_losses=2)
    gate = RiskGate(RiskConfig(), volume_cfg=vol)
    decision = gate.evaluate(_intent(), 2.0, _account(consecutive_losses=5))
    assert decision.sizing_mode == "dynamic"


def test_live_config_always_sizes_exactly_0_01_lots():
    # The live settings (config/volume.py): fixed 0.01 lots whatever the equity,
    # stop distance or losing streak.
    from config.volume import VOLUME
    gate = RiskGate(RiskConfig(), kill_switch_cfg=KillSwitchConfig(enabled=False), volume_cfg=VOLUME)
    for equity in (500, 10_000, 1_000_000):
        for streak in (0, 1, 2, 5):
            for sl in (15.0, 80.0, 400.0):
                d = gate.evaluate(_intent(sl=sl, tp=2 * sl), 2.0, _account(equity=equity, balance=equity,
                                                                           consecutive_losses=streak))
                assert d.approved and d.sizing_mode == "static" and d.static_lots == 0.01
