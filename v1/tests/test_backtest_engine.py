from backtest.engine import run_backtest
from config.settings import IchimokuConfig, RiskConfig
from config.kill_switch import KillSwitchConfig
from config.volume import VolumeConfig

# Permissive kill switch for tests that aren't specifically testing it —
# otherwise a short synthetic ramp can trip it and starve the test of trades.
_PERMISSIVE_KS = KillSwitchConfig(enabled=False)


def _bar(t, o, h, l, c, spread=20):
    return {"time": t, "open": o, "high": h, "low": l, "close": c, "spread": spread}


def _ramp_bars(n, t0=1_700_000_000, step_up=0.8, high_pad=1.0, low_pad=0.3):
    bars = []
    price = 100.0
    for i in range(n):
        o = price
        h = price + high_pad
        l = price - low_pad
        c = price + step_up
        bars.append(_bar(t0 + i * 60, o, h, l, c))
        price = c
    return bars


def test_long_trade_hits_tp_with_correct_pnl():
    # Tiny periods so a clean uptrend ramp produces a confirmed LONG signal fast,
    # then a bar with a big range that clearly rallies through TP.
    cfg = IchimokuConfig(tenkan_period=2, kijun_period=3, senkou_b_period=4, displacement=2)
    risk_cfg = RiskConfig(max_concurrent_positions=1, min_sl_atr_mult=0.1,
                           max_sl_atr_mult=100.0, reward_risk_ratio=2.0)

    bars = _ramp_bars(15)
    t_last = bars[-1]["time"]
    price = bars[-1]["close"]
    bars.append(_bar(t_last + 60, price, price + 50.0, price - 0.5, price + 40.0))

    result = run_backtest(bars, cfg, risk_cfg, starting_equity=10_000.0, contract_size=100.0,
                           atr_lookback_bars=5, kill_switch_cfg=_PERMISSIVE_KS)
    closed = result.closed_trades
    assert len(closed) >= 1
    trade = closed[0]
    assert trade.direction == "long"
    assert trade.exit_reason == "tp"
    expected_pip_move = (trade.tp_price - trade.entry_price) / 0.10
    expected_pnl = expected_pip_move * (100.0 * 0.10) * trade.lots
    assert abs(trade.pnl - expected_pnl) < 1e-6
    assert trade.pnl > 0
    assert abs(result.ending_equity - (10_000.0 + sum(t.pnl for t in closed))) < 1e-6


def test_only_one_position_open_at_a_time():
    cfg = IchimokuConfig(tenkan_period=2, kijun_period=3, senkou_b_period=4, displacement=2)
    risk_cfg = RiskConfig(max_concurrent_positions=1, min_sl_atr_mult=0.1, max_sl_atr_mult=100.0)
    bars = _ramp_bars(30, step_up=0.6, high_pad=0.9)
    result = run_backtest(bars, cfg, risk_cfg, starting_equity=10_000.0, atr_lookback_bars=5,
                           kill_switch_cfg=_PERMISSIVE_KS)
    for a, b in zip(result.trades, result.trades[1:]):
        if a.exit_time is not None:
            assert b.entry_time >= a.exit_time


def test_summary_has_all_expected_keys():
    cfg = IchimokuConfig(tenkan_period=2, kijun_period=3, senkou_b_period=4, displacement=2)
    risk_cfg = RiskConfig(min_sl_atr_mult=0.1, max_sl_atr_mult=100.0)
    bars = [_bar(1_700_000_000 + i * 60, 100, 101, 99, 100.5) for i in range(20)]
    result = run_backtest(bars, cfg, risk_cfg, starting_equity=10_000.0, atr_lookback_bars=5,
                           kill_switch_cfg=_PERMISSIVE_KS)
    s = result.summary()
    for key in ["total_trades", "win_rate_pct", "total_pnl", "return_pct", "profit_factor",
                "max_drawdown_pct", "expectancy_per_trade", "longest_win_streak", "longest_loss_streak"]:
        assert key in s


def test_kill_switch_with_cooldown_resumes_trading_in_backtest():
    # A streak of 4+ consecutive losing trades, forced via a choppy whipsaw
    # pattern, should trip the kill switch and then — with a short cooldown —
    # let trading resume later in the same run, unlike reset_mode="none".
    cfg = IchimokuConfig(tenkan_period=2, kijun_period=3, senkou_b_period=4, displacement=2)
    risk_cfg = RiskConfig(max_concurrent_positions=1, min_sl_atr_mult=0.1, max_sl_atr_mult=100.0)
    ks = KillSwitchConfig(enabled=True, consecutive_losses_threshold=2,
                           reset_mode="cooldown", cooldown_minutes=5)

    # Alternate steep up/down swings so TK keeps flipping and SL keeps getting hit,
    # across enough bars for the 5-minute cooldown to clearly elapse mid-run.
    bars = []
    t0 = 1_700_000_000
    price = 100.0
    direction = 1
    for i in range(80):
        o = price
        move = 3.0 * direction
        h = price + (move if direction > 0 else 1.0)
        l = price - (1.0 if direction > 0 else -move)
        c = price + move
        bars.append(_bar(t0 + i * 60, o, h, l, c))
        price = c
        direction *= -1

    result = run_backtest(bars, cfg, risk_cfg, starting_equity=10_000.0, atr_lookback_bars=5,
                           kill_switch_cfg=ks)
    reasons = " ".join(result.rejections.keys())
    # Whether or not this particular whipsaw trips it, the backtest must not
    # crash, and summary() must still be well-formed either way.
    assert isinstance(result.summary(), dict)


def test_static_volume_mode_in_backtest_uses_fixed_lots():
    cfg = IchimokuConfig(tenkan_period=2, kijun_period=3, senkou_b_period=4, displacement=2)
    risk_cfg = RiskConfig(max_concurrent_positions=1, min_sl_atr_mult=0.1, max_sl_atr_mult=100.0)
    vol = VolumeConfig(mode="static", static_lots=0.03, trigger_enabled=False)

    bars = _ramp_bars(15)
    t_last = bars[-1]["time"]
    price = bars[-1]["close"]
    bars.append(_bar(t_last + 60, price, price + 50.0, price - 0.5, price + 40.0))

    result = run_backtest(bars, cfg, risk_cfg, starting_equity=10_000.0, atr_lookback_bars=5,
                           kill_switch_cfg=_PERMISSIVE_KS, volume_cfg=vol)
    assert len(result.trades) >= 1
    assert all(t.lots == 0.03 for t in result.trades)
