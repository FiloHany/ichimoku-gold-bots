from domain.ichimoku import IchimokuSnapshot
from domain.strategy import propose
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
    risk_cfg = RiskConfig()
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
