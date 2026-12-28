"""
Triple-confirmation Ichimoku strategy: TK cross direction + price vs cloud +
Chikou vs price-N-bars-ago must all agree before proposing a trade. A bare TK
cross alone whipsaws constantly on a 1-minute chart; requiring all three is the
standard, slower, more deliberate reading of the indicator — deliberately
trades less often in exchange for fewer false signals.
"""
from __future__ import annotations
from dataclasses import replace
from domain.ichimoku import IchimokuSnapshot
from domain.trade_intent import TradeIntent, Direction
from config.settings import IchimokuConfig, RiskConfig


NO_SIGNAL = "no signal this bar"


def propose(
    snap: IchimokuSnapshot,
    atr_pips: float,
    pip_size: float,
    cfg: IchimokuConfig,
    risk_cfg: RiskConfig,
) -> TradeIntent | None:
    """The trade to place on this bar, or None. Used by the backtest; the live
    loop calls propose_with_note() so the journal also says WHY there is none."""
    return propose_with_note(snap, atr_pips, pip_size, cfg, risk_cfg)[0]


def propose_with_note(
    snap: IchimokuSnapshot,
    atr_pips: float,
    pip_size: float,
    cfg: IchimokuConfig,
    risk_cfg: RiskConfig,
) -> tuple[TradeIntent | None, str]:
    intent = _signal(snap, atr_pips, pip_size, cfg, risk_cfg)
    if intent is None:
        return None, NO_SIGNAL
    return _apply_scalper_limit(intent, risk_cfg)


def _apply_scalper_limit(intent: TradeIntent, risk_cfg: RiskConfig) -> tuple[TradeIntent | None, str]:
    """Scalper mode: the target may never exceed max_tp_pips (see config/settings.py)."""
    cap = risk_cfg.max_tp_pips
    if cap is None or intent.tp_pips <= cap:
        return intent, intent.reason
    if risk_cfg.scalp_mode == "cap":
        sl_pips = cap / risk_cfg.reward_risk_ratio
        note = f"{intent.reason} | scalper cap: TP {intent.tp_pips:.0f}->{cap:.0f}p, SL {intent.sl_pips:.0f}->{sl_pips:.0f}p"
        return replace(intent, sl_pips=sl_pips, tp_pips=cap, reason=note), note
    return None, (f"scalper skip: {intent.direction.value} signal needs a {intent.tp_pips:.0f}-pip target "
                  f"(max {cap:.0f})")


def _signal(
    snap: IchimokuSnapshot,
    atr_pips: float,
    pip_size: float,
    cfg: IchimokuConfig,
    risk_cfg: RiskConfig,
) -> TradeIntent | None:
    """v1's original triple-confirmation signal and Kijun/ATR stop, unchanged."""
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
        f" | tenkan={snap.tenkan:.3f} kijun={snap.kijun:.3f}"
        f" cloud=[{snap.cloud_bottom:.3f},{snap.cloud_top:.3f}] price={snap.price:.3f}"
    )

    return TradeIntent(direction=direction, sl_pips=sl_pips, tp_pips=tp_pips, reason=reason)
