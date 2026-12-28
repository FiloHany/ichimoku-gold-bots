from __future__ import annotations


def pip_value_per_lot(contract_size: float, pip_size: float) -> float:
    return float(contract_size) * float(pip_size)


def lots_from_risk(
    risk_amount: float,
    sl_pips: float,
    contract_size: float,
    pip_size: float,
    volume_min: float = 0.01,
    volume_max: float = 5.0,
    volume_step: float = 0.01,
) -> float:
    if sl_pips <= 0 or risk_amount <= 0:
        return 0.0
    pv = pip_value_per_lot(contract_size, pip_size)
    raw_lots = risk_amount / (sl_pips * pv)
    return _clamp_to_broker_step(raw_lots, volume_min, volume_max, volume_step)


def _clamp_to_broker_step(lots: float, volume_min: float, volume_max: float, volume_step: float) -> float:
    stepped = round(lots / volume_step) * volume_step
    clamped = max(volume_min, min(stepped, volume_max))
    return round(clamped, 2)


def resolve_lot_size(
    decision,  # risk.risk_gate.RiskDecision — not type-hinted to avoid a circular import
    intent,
    contract_size: float,
    pip_size: float,
    volume_min: float = 0.01,
    volume_max: float = 5.0,
    volume_step: float = 0.01,
) -> float:
    """Single place that turns an approved RiskDecision into an actual lot size,
    for either sizing mode — so the live engine and the backtest engine can't
    silently diverge on how "static" vs "dynamic" gets interpreted."""
    if not decision.approved:
        return 0.0
    if decision.sizing_mode == "static":
        if decision.static_lots is None:
            return 0.0
        return _clamp_to_broker_step(decision.static_lots, volume_min, volume_max, volume_step)
    if decision.risk_amount is None:
        return 0.0
    return lots_from_risk(decision.risk_amount, intent.sl_pips, contract_size, pip_size,
                           volume_min, volume_max, volume_step)
