from domain.ichimoku import IchimokuSnapshot
from domain.strategy import propose
from domain.trade_intent import Direction
from config.settings import IchimokuConfig, RiskConfig

# v2 adds require_cloud_thickness_confirmation and require_mtf_alignment, both
# defaulting True — tests that aren't specifically about those two features
# disable them here, same as v1's behavior, so the TK/cloud/chikou logic they
# actually test isn't entangled with unrelated new filters.
_BASE_CFG = IchimokuConfig(require_cloud_thickness_confirmation=False, require_mtf_alignment=False)


def _snap(tenkan, kijun, senkou_a, senkou_b, price, chikou_close, close_n_back):
    return IchimokuSnapshot(
        tenkan=tenkan, kijun=kijun, senkou_a=senkou_a, senkou_b=senkou_b,
        chikou_close=chikou_close, close_n_back=close_n_back, price=price,
    )


def test_all_bullish_signals_produce_long():
    snap = _snap(tenkan=110, kijun=108, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)
    risk_cfg = RiskConfig()
    intent = propose(snap, atr_pips=20.0, pip_size=0.10, cfg=_BASE_CFG, risk_cfg=risk_cfg)
    assert intent is not None
    assert intent.direction == Direction.LONG
    assert intent.sl_pips > 0
    assert intent.tp_pips == intent.sl_pips * risk_cfg.reward_risk_ratio


def test_all_bearish_signals_produce_short():
    snap = _snap(tenkan=100, kijun=103, senkou_a=106, senkou_b=108, price=98, chikou_close=98, close_n_back=101)
    intent = propose(snap, atr_pips=20.0, pip_size=0.10, cfg=_BASE_CFG, risk_cfg=RiskConfig())
    assert intent is not None
    assert intent.direction == Direction.SHORT


def test_tk_bullish_but_price_inside_cloud_refuses():
    snap = _snap(tenkan=110, kijun=108, senkou_a=105, senkou_b=112, price=108, chikou_close=108, close_n_back=104)
    assert propose(snap, atr_pips=20.0, pip_size=0.10, cfg=_BASE_CFG, risk_cfg=RiskConfig()) is None


def test_tk_bullish_cloud_ok_but_chikou_disagrees_refuses():
    snap = _snap(tenkan=110, kijun=108, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=115)
    assert propose(snap, atr_pips=20.0, pip_size=0.10, cfg=_BASE_CFG, risk_cfg=RiskConfig()) is None


def test_no_atr_refuses():
    snap = _snap(tenkan=110, kijun=108, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)
    risk_cfg = RiskConfig()
    assert propose(snap, atr_pips=None, pip_size=0.10, cfg=_BASE_CFG, risk_cfg=risk_cfg) is None
    assert propose(snap, atr_pips=0, pip_size=0.10, cfg=_BASE_CFG, risk_cfg=risk_cfg) is None


def test_sl_clamped_to_atr_bounds():
    snap = _snap(tenkan=110, kijun=10, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)
    risk_cfg = RiskConfig()
    atr_pips = 20.0
    intent = propose(snap, atr_pips=atr_pips, pip_size=0.10, cfg=_BASE_CFG, risk_cfg=risk_cfg)
    assert intent is not None
    assert intent.sl_pips <= risk_cfg.max_sl_atr_mult * atr_pips + 1e-9

    snap2 = _snap(tenkan=113, kijun=111.9999, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)
    intent2 = propose(snap2, atr_pips=atr_pips, pip_size=0.10, cfg=_BASE_CFG, risk_cfg=risk_cfg)
    assert intent2 is not None
    assert intent2.sl_pips >= risk_cfg.min_sl_atr_mult * atr_pips - 1e-9


# --- NEW in v2: cloud-thickness confirmation --------------------------------

def test_thin_cloud_blocks_signal_even_with_everything_else_bullish():
    cfg = IchimokuConfig(require_cloud_thickness_confirmation=True, min_cloud_thickness_atr_mult=0.5,
                          require_mtf_alignment=False)
    # Cloud only 0.2 wide; at atr_pips=20 (i.e. $2.00) and pip_size=0.10, that's
    # 2 pips of thickness against a 10-pip (0.5 x 20) requirement — too thin.
    snap = _snap(tenkan=110, kijun=108, senkou_a=105.0, senkou_b=105.2, price=112, chikou_close=112, close_n_back=109)
    assert propose(snap, atr_pips=20.0, pip_size=0.10, cfg=cfg, risk_cfg=RiskConfig()) is None


def test_thick_cloud_allows_signal():
    cfg = IchimokuConfig(require_cloud_thickness_confirmation=True, min_cloud_thickness_atr_mult=0.5,
                          require_mtf_alignment=False)
    # Cloud 3.0 wide -> 30 pips, comfortably over the 10-pip requirement.
    snap = _snap(tenkan=110, kijun=108, senkou_a=102.0, senkou_b=105.0, price=112, chikou_close=112, close_n_back=109)
    intent = propose(snap, atr_pips=20.0, pip_size=0.10, cfg=cfg, risk_cfg=RiskConfig())
    assert intent is not None
    assert intent.direction == Direction.LONG


# --- NEW in v2: multi-timeframe alignment -----------------------------------

def test_mtf_alignment_blocks_when_higher_tf_disagrees():
    cfg = IchimokuConfig(require_mtf_alignment=True, require_cloud_thickness_confirmation=False)
    lower_tf = _snap(tenkan=110, kijun=108, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)
    # Higher TF bearish (tenkan < kijun) — disagrees with the lower-TF LONG setup.
    higher_tf = _snap(tenkan=90, kijun=95, senkou_a=98, senkou_b=100, price=85, chikou_close=85, close_n_back=92)
    assert propose(lower_tf, atr_pips=20.0, pip_size=0.10, cfg=cfg, risk_cfg=RiskConfig(),
                    higher_tf_snap=higher_tf) is None


def test_mtf_alignment_allows_when_higher_tf_agrees():
    cfg = IchimokuConfig(require_mtf_alignment=True, require_cloud_thickness_confirmation=False)
    lower_tf = _snap(tenkan=110, kijun=108, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)
    higher_tf = _snap(tenkan=50, kijun=45, senkou_a=40, senkou_b=38, price=55, chikou_close=55, close_n_back=48)
    intent = propose(lower_tf, atr_pips=20.0, pip_size=0.10, cfg=cfg, risk_cfg=RiskConfig(),
                      higher_tf_snap=higher_tf)
    assert intent is not None
    assert intent.direction == Direction.LONG


def test_mtf_alignment_blocks_when_higher_tf_snapshot_missing():
    cfg = IchimokuConfig(require_mtf_alignment=True, require_cloud_thickness_confirmation=False)
    snap = _snap(tenkan=110, kijun=108, senkou_a=105, senkou_b=103, price=112, chikou_close=112, close_n_back=109)
    assert propose(snap, atr_pips=20.0, pip_size=0.10, cfg=cfg, risk_cfg=RiskConfig(), higher_tf_snap=None) is None
