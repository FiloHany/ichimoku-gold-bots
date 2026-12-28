"""
Triple-confirmation Ichimoku strategy: TK cross direction + price vs cloud +
Chikou vs price-N-bars-ago must all agree before proposing a trade. A bare TK
cross alone whipsaws constantly on a 1-minute chart; requiring all three is the
standard, slower, more deliberate reading of the indicator — deliberately
trades less often in exchange for fewer false signals.
"""
from __future__ import annotations
from domain.ichimoku import IchimokuSnapshot
from domain.trade_intent import TradeIntent, Direction
from config.settings import IchimokuConfig, RiskConfig


def propose(
    snap: IchimokuSnapshot,
    atr_pips: float,
    pip_size: float,
    cfg: IchimokuConfig,
    risk_cfg: RiskConfig,
    higher_tf_snap: IchimokuSnapshot | None = None,
) -> TradeIntent | None:
    if atr_pips is None or atr_pips <= 0:
        return None

    long_ok = snap.tk_bullish
    short_ok = snap.tk_bearish

    if cfg.require_cloud_confirmation:
        long_ok = long_ok and snap.price_above_cloud
        short_ok = short_ok and snap.price_below_cloud

    if cfg.require_chikou_confirmation:
        long_ok = long_ok and snap.chikou_bullish
        short_ok = short_ok and snap.chikou_bearish

    # A thin/compressed cloud is the classic Ichimoku false-breakout zone —
    # price can punch through a weak cloud on noise alone. Require real
    # separation between Senkou A and B, scaled to current volatility (ATR),
    # before trusting the breakout.
    if cfg.require_cloud_thickness_confirmation:
        cloud_thickness_pips = abs(snap.senkou_a - snap.senkou_b) / pip_size
        thick_enough = cloud_thickness_pips >= cfg.min_cloud_thickness_atr_mult * atr_pips
        long_ok = long_ok and thick_enough
        short_ok = short_ok and thick_enough

    # Require the higher timeframe's own trend reading to agree — a lower-
    # timeframe signal firing directly against the larger trend is exactly
    # the kind of noise this filter exists to reject. No opinion from the
    # higher timeframe (not enough of its own history yet) blocks both
    # directions rather than letting either one through unchecked.
    if cfg.require_mtf_alignment:
        if higher_tf_snap is None:
            long_ok = short_ok = False
        else:
            long_ok = long_ok and higher_tf_snap.tk_bullish and not higher_tf_snap.price_below_cloud
            short_ok = short_ok and higher_tf_snap.tk_bearish and not higher_tf_snap.price_above_cloud

    if not long_ok and not short_ok:
        return None
    if long_ok and short_ok:
        # Shouldn't be reachable given TK direction is mutually exclusive, but
        # refuse rather than guess if it ever happens.
        return None

    direction = Direction.LONG if long_ok else Direction.SHORT
    kijun_dist_pips = abs(snap.price - snap.kijun) / pip_size

    sl_pips = max(
        risk_cfg.min_sl_atr_mult * atr_pips,
        min(kijun_dist_pips, risk_cfg.max_sl_atr_mult * atr_pips),
    )
    tp_pips = sl_pips * risk_cfg.reward_risk_ratio

    reason = (
        f"{'bullish' if direction == Direction.LONG else 'bearish'} TK cross"
        f"{' + price vs cloud' if cfg.require_cloud_confirmation else ''}"
        f"{' + Chikou confirm' if cfg.require_chikou_confirmation else ''}"
        f"{' + cloud thickness' if cfg.require_cloud_thickness_confirmation else ''}"
        f"{' + higher-TF alignment' if cfg.require_mtf_alignment else ''}"
        f" | tenkan={snap.tenkan:.3f} kijun={snap.kijun:.3f}"
        f" cloud=[{snap.cloud_bottom:.3f},{snap.cloud_top:.3f}] price={snap.price:.3f}"
    )

    return TradeIntent(direction=direction, sl_pips=sl_pips, tp_pips=tp_pips, reason=reason)
