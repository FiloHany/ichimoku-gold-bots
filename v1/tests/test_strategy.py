from domain.ichimoku import IchimokuSnapshot
from domain.strategy import propose, propose_with_note, NO_SIGNAL
from domain.trade_intent import Direction
from config.settings import IchimokuConfig, RiskConfig


def _snap(tenkan, kijun, senkou_a, senkou_b, price, chikou_close, close_n_back):
    return IchimokuSnapshot(
        tenkan=tenkan, kijun=kijun, senkou_a=senkou_a, senkou_b=senkou_b,
        chikou_close=chikou_close, close_n_back=close_n_back, price=price,
    )


def test_all_bullish_signals_produce_long():
    snap = _snap(tenkan=110, kijun=108, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)
    cfg = IchimokuConfig()
    risk_cfg = RiskConfig()
    intent = propose(snap, atr_pips=20.0, pip_size=0.10, cfg=cfg, risk_cfg=risk_cfg)
    assert intent is not None
    assert intent.direction == Direction.LONG
    assert intent.sl_pips > 0
    assert intent.tp_pips == intent.sl_pips * risk_cfg.reward_risk_ratio


def test_all_bearish_signals_produce_short():
    snap = _snap(tenkan=100, kijun=103, senkou_a=106, senkou_b=108, price=98, chikou_close=98, close_n_back=101)
    cfg = IchimokuConfig()
    risk_cfg = RiskConfig()
    intent = propose(snap, atr_pips=20.0, pip_size=0.10, cfg=cfg, risk_cfg=risk_cfg)
    assert intent is not None
    assert intent.direction == Direction.SHORT


def test_tk_bullish_but_price_inside_cloud_refuses():
    # Tenkan>Kijun but price sits inside the cloud — cloud confirmation fails.
    snap = _snap(tenkan=110, kijun=108, senkou_a=105, senkou_b=112, price=108, chikou_close=108, close_n_back=104)
    cfg = IchimokuConfig()
    risk_cfg = RiskConfig()
    intent = propose(snap, atr_pips=20.0, pip_size=0.10, cfg=cfg, risk_cfg=risk_cfg)
    assert intent is None


def test_tk_bullish_cloud_ok_but_chikou_disagrees_refuses():
    # Tenkan>Kijun, price above cloud, but chikou (current close vs close N back) bearish.
    snap = _snap(tenkan=110, kijun=108, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=115)
    cfg = IchimokuConfig()
    risk_cfg = RiskConfig()
    intent = propose(snap, atr_pips=20.0, pip_size=0.10, cfg=cfg, risk_cfg=risk_cfg)
    assert intent is None


def test_no_atr_refuses():
    snap = _snap(tenkan=110, kijun=108, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)
    cfg = IchimokuConfig()
    risk_cfg = RiskConfig()
    assert propose(snap, atr_pips=None, pip_size=0.10, cfg=cfg, risk_cfg=risk_cfg) is None
    assert propose(snap, atr_pips=0, pip_size=0.10, cfg=cfg, risk_cfg=risk_cfg) is None


def test_sl_clamped_to_atr_bounds():
    # Kijun extremely far from price -> SL should clamp to max_sl_atr_mult * atr.
    snap = _snap(tenkan=110, kijun=10, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)
    cfg = IchimokuConfig()
    risk_cfg = RiskConfig(max_tp_pips=None)  # the 160-pip target here would be a scalper skip
    atr_pips = 20.0
    intent = propose(snap, atr_pips=atr_pips, pip_size=0.10, cfg=cfg, risk_cfg=risk_cfg)
    assert intent is not None
    assert intent.sl_pips <= risk_cfg.max_sl_atr_mult * atr_pips + 1e-9

    # Kijun extremely close to price (but still below, so TK stays bullish) ->
    # SL should clamp to min_sl_atr_mult * atr rather than the near-zero raw distance.
    snap2 = _snap(tenkan=113, kijun=111.9999, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)
    intent2 = propose(snap2, atr_pips=atr_pips, pip_size=0.10, cfg=cfg, risk_cfg=risk_cfg)
    assert intent2 is not None
    assert intent2.sl_pips >= risk_cfg.min_sl_atr_mult * atr_pips - 1e-9


# --- scalper mode: target never above max_tp_pips --------------------------
# Kijun 8 pips' worth below price -> raw SL 80 pips (4 x ATR 20), TP 160 pips.
_BIG = dict(tenkan=110, kijun=104, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)
# Kijun 4 below -> SL 40 pips, TP 80 pips: already a scalp.
_SMALL = dict(tenkan=110, kijun=108, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)


def test_scalper_is_on_by_default_since_2026_12_22():
    assert RiskConfig().max_tp_pips == 100.0 and RiskConfig().scalp_mode == "skip"


def test_default_config_skips_a_big_target_and_keeps_a_small_one():
    intent, note = propose_with_note(_snap(**_BIG), 20.0, 0.10, IchimokuConfig(), RiskConfig())
    assert intent is None and note.startswith("scalper skip")
    small = propose(_snap(**_SMALL), atr_pips=20.0, pip_size=0.10, cfg=IchimokuConfig(), risk_cfg=RiskConfig())
    assert small is not None and abs(small.tp_pips - 80.0) < 1e-9 and abs(small.sl_pips - 40.0) < 1e-9


def test_skip_refuses_a_signal_whose_target_is_over_the_cap():
    intent, note = propose_with_note(_snap(**_BIG), 20.0, 0.10, IchimokuConfig(), RiskConfig(max_tp_pips=100.0))
    assert intent is None
    assert note.startswith("scalper skip") and "160-pip" in note


def test_skip_keeps_small_target_trades_exactly_as_v1_made_them():
    off = propose(_snap(**_SMALL), atr_pips=20.0, pip_size=0.10, cfg=IchimokuConfig(), risk_cfg=RiskConfig(max_tp_pips=None))
    on = propose(_snap(**_SMALL), atr_pips=20.0, pip_size=0.10, cfg=IchimokuConfig(), risk_cfg=RiskConfig(max_tp_pips=100.0))
    assert on == off and abs(on.tp_pips - 80.0) < 1e-9 and abs(on.sl_pips - 40.0) < 1e-9


def test_target_exactly_at_the_cap_is_allowed():
    intent = propose(_snap(**_SMALL), atr_pips=20.0, pip_size=0.10, cfg=IchimokuConfig(),
                     risk_cfg=RiskConfig(max_tp_pips=80.0))
    assert intent is not None and abs(intent.tp_pips - 80.0) < 1e-9


def test_cap_mode_shrinks_tp_to_cap_and_sl_to_keep_2r():
    intent, note = propose_with_note(_snap(**_BIG), 20.0, 0.10, IchimokuConfig(), RiskConfig(max_tp_pips=100.0, scalp_mode="cap"))
    assert abs(intent.tp_pips - 100.0) < 1e-9 and abs(intent.sl_pips - 50.0) < 1e-9
    assert intent.direction == Direction.LONG and "scalper cap" in note


def test_none_turns_scalper_off():
    intent = propose(_snap(**_BIG), atr_pips=20.0, pip_size=0.10, cfg=IchimokuConfig(), risk_cfg=RiskConfig(max_tp_pips=None))
    assert abs(intent.tp_pips - 160.0) < 1e-9


def test_no_signal_note_is_unchanged():
    snap = _snap(tenkan=110, kijun=108, senkou_a=105, senkou_b=112, price=108, chikou_close=108, close_n_back=104)
    assert propose_with_note(snap, 20.0, 0.10, IchimokuConfig(), RiskConfig()) == (None, NO_SIGNAL)
