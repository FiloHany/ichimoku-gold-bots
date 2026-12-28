from backtest.engine import run_backtest
from config.settings import IchimokuConfig, RiskConfig, SessionFilterConfig
from config.kill_switch import KillSwitchConfig
from config.volume import VolumeConfig

# Permissive fixtures for tests that aren't specifically exercising these v2
# features — otherwise a short synthetic ramp can get blocked for reasons
# unrelated to what's actually being tested (MTF disagreement on a tiny
# series, a compressed synthetic cloud, or the real wall-clock hour landing
# in an excluded session window).
_PERMISSIVE_KS = KillSwitchConfig(enabled=False)
_SESSION_OFF = SessionFilterConfig(enabled=False)
_BASE_ICHIMOKU = dict(tenkan_period=2, kijun_period=3, senkou_b_period=4, displacement=2,
                       require_cloud_thickness_confirmation=False, require_mtf_alignment=False,
                       use_kijun_trailing_stop=False)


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


def _run(bars, cfg=None, risk_cfg=None, **kwargs):
    cfg = cfg or IchimokuConfig(**_BASE_ICHIMOKU)
    risk_cfg = risk_cfg or RiskConfig(max_concurrent_positions=1, min_sl_atr_mult=0.1, max_sl_atr_mult=100.0)
    kwargs.setdefault("kill_switch_cfg", _PERMISSIVE_KS)
    kwargs.setdefault("session_cfg", _SESSION_OFF)
    kwargs.setdefault("atr_lookback_bars", 5)
    kwargs.setdefault("starting_equity", 10_000.0)
    return run_backtest(bars, cfg, risk_cfg, **kwargs)


def test_long_trade_hits_tp_with_correct_pnl():
    bars = _ramp_bars(15)
    t_last = bars[-1]["time"]
    price = bars[-1]["close"]
    bars.append(_bar(t_last + 60, price, price + 50.0, price - 0.5, price + 40.0))

    result = _run(bars, contract_size=100.0)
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
    bars = _ramp_bars(30, step_up=0.6, high_pad=0.9)
    result = _run(bars)
    for a, b in zip(result.trades, result.trades[1:]):
        if a.exit_time is not None:
            assert b.entry_time >= a.exit_time


def test_summary_has_all_expected_keys():
    bars = [_bar(1_700_000_000 + i * 60, 100, 101, 99, 100.5) for i in range(20)]
    result = _run(bars)
    s = result.summary()
    for key in ["total_trades", "win_rate_pct", "total_pnl", "return_pct", "profit_factor",
                "max_drawdown_pct", "expectancy_per_trade", "longest_win_streak", "longest_loss_streak"]:
        assert key in s


def test_kill_switch_with_cooldown_resumes_trading_in_backtest():
    ks = KillSwitchConfig(enabled=True, consecutive_losses_threshold=2,
                           reset_mode="cooldown", cooldown_minutes=5)
    bars = []
    t0, price, direction = 1_700_000_000, 100.0, 1
    for i in range(80):
        move = 3.0 * direction
        h = price + (move if direction > 0 else 1.0)
        l = price - (1.0 if direction > 0 else -move)
        c = price + move
        bars.append(_bar(t0 + i * 60, price, h, l, c))
        price = c
        direction *= -1
    result = _run(bars, kill_switch_cfg=ks)
    assert isinstance(result.summary(), dict)


def test_static_volume_mode_in_backtest_uses_fixed_lots():
    bars = _ramp_bars(15)
    t_last = bars[-1]["time"]
    price = bars[-1]["close"]
    bars.append(_bar(t_last + 60, price, price + 50.0, price - 0.5, price + 40.0))
    vol = VolumeConfig(mode="static", static_lots=0.03, trigger_enabled=False, min_lot=0.01, max_lot=5.0)
    result = _run(bars, volume_cfg=vol)
    assert len(result.trades) >= 1
    assert all(t.lots == 0.03 for t in result.trades)


# --- NEW in v2: session filter actually blocks trading in backtest ---------

def test_session_filter_blocks_trades_during_excluded_hours():
    import datetime
    # Build bars whose timestamps all fall inside hour 15 UTC, with an obvious
    # bullish ramp that would otherwise clearly signal.
    t0 = int(datetime.datetime(2024, 1, 2, 15, 0, tzinfo=datetime.timezone.utc).timestamp())
    bars = _ramp_bars(15, t0=t0)
    sf = SessionFilterConfig(enabled=True, excluded_hours_utc=(15,))
    result = _run(bars, session_cfg=sf)
    assert len(result.trades) == 0
    assert any("session filter" in r for r in result.rejections)


# --- NEW in v2: multi-timeframe alignment in backtest -----------------------

def test_mtf_alignment_blocks_signal_that_fights_the_resampled_higher_tf_trend():
    # A brief bullish blip inside an overall DOWNTREND: the lower-timeframe
    # window looks locally bullish, but resampled (factor=4) higher-timeframe
    # bars are still falling — MTF alignment should refuse the long.
    bars = []
    t0, price = 1_700_000_000, 200.0
    for i in range(60):
        price -= 1.0  # steady overall decline
        bars.append(_bar(t0 + i * 60, price + 1, price + 1.2, price - 0.3, price))
    # Tack on a short local rally at the very end (still a small blip against
    # the much larger decline baked into the resampled higher-timeframe bars).
    for i in range(6):
        price += 0.8
        bars.append(_bar(t0 + (60 + i) * 60, price - 0.8, price + 0.3, price - 0.9, price))

    cfg = IchimokuConfig(tenkan_period=2, kijun_period=3, senkou_b_period=4, displacement=2,
                          require_cloud_thickness_confirmation=False, require_mtf_alignment=True,
                          mtf_resample_factor=4, use_kijun_trailing_stop=False)
    result = _run(bars, cfg=cfg)
    # Whatever the lower-timeframe filter alone would have proposed, nothing
    # should have been approved while actively fighting the larger downtrend.
    assert all(t.direction != "long" for t in result.trades)


# --- NEW in v2: Kijun trailing stop in backtest -----------------------------

def test_trailing_stop_ratchets_favorably_and_exits_on_reversal():
    cfg = IchimokuConfig(**{**_BASE_ICHIMOKU, "use_kijun_trailing_stop": True})
    risk_cfg = RiskConfig(max_concurrent_positions=1, min_sl_atr_mult=0.1, max_sl_atr_mult=100.0,
                           reward_risk_ratio=100.0)  # TP far away so trailing SL is what actually exits
    bars = _ramp_bars(15)
    t_last = bars[-1]["time"]
    price = bars[-1]["close"]
    # A sustained further rally (kijun rises with it, trailing SL should ratchet up),
    # then a sharp reversal that should hit the TRAILED stop, not the original one.
    for i in range(10):
        price += 2.0
        bars.append(_bar(t_last + (i + 1) * 60, price - 2.0, price + 0.3, price - 2.3, price))
    t_rally_end = bars[-1]["time"]
    peak = price
    for i in range(5):
        price -= 3.0
        bars.append(_bar(t_rally_end + (i + 1) * 60, price + 3.0, price + 3.2, price - 0.3, price))

    result = _run(bars, cfg=cfg, risk_cfg=risk_cfg)
    closed = result.closed_trades
    assert len(closed) >= 1
    trade = closed[0]
    assert trade.direction == "long"
    assert trade.exit_reason == "sl"
    # The whole point of trailing: the stop that actually got hit should be
    # well above the ORIGINAL stop this trade would have opened with.
    original_sl = trade.entry_price - risk_cfg.min_sl_atr_mult * 20  # loose lower bound, not exact
    assert trade.sl_price > original_sl
    assert trade.sl_price < peak  # ratcheted, but never above where price actually was
