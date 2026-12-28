"""Live Ichimoku trading loop — v2."""
from __future__ import annotations
import logging
import time
from datetime import timedelta, datetime, timezone

from config.settings import RISK, EXECUTION, ICHIMOKU
from domain.ichimoku import compute_ichimoku
from domain.strategy import propose
from domain.resample import resample_bars
from domain.trailing import next_trailing_sl
from domain.trade_intent import Direction
from risk.risk_gate import RiskGate, AccountState
from data.price_sources import connect_mt5, resolve_symbol, get_closed_bars
from state.db import log_decision, has_decision, journal_stats

log = logging.getLogger("ichimoku_orchestrator_v2")


def _bar_id(symbol: str, bar) -> str:
    # The closed bar's own timestamp is a stable, unique key per symbol+timeframe —
    # exactly one decision is ever made per closed bar, restart-proof via has_decision().
    return f"{symbol}-{EXECUTION.timeframe}-{int(bar['time'])}"


def _manage_trailing_stop(client, bars: list) -> None:
    """Checked every poll, not just on a new bar — trails any open position
    this system owns (matched by symbol+magic) toward Kijun-sen. Ratchet only:
    next_trailing_sl() refuses to move the stop against the trade."""
    positions = client.open_positions()
    if not positions:
        return
    snap = compute_ichimoku(
        [float(b["high"]) for b in bars], [float(b["low"]) for b in bars], [float(b["close"]) for b in bars],
        tenkan_period=ICHIMOKU.tenkan_period, kijun_period=ICHIMOKU.kijun_period,
        senkou_b_period=ICHIMOKU.senkou_b_period, displacement=ICHIMOKU.displacement,
    )
    if snap is None:
        return
    for p in positions:
        direction = Direction.LONG if p.type == 0 else Direction.SHORT  # mt5.POSITION_TYPE_BUY == 0
        new_sl = next_trailing_sl(direction, float(p.sl), snap.kijun)
        if new_sl is None:
            continue
        ok = client.modify_position_sl(p.ticket, new_sl, keep_tp=float(p.tp))
        log.info(f"trailing stop: ticket={p.ticket} {direction.value} sl {p.sl:.3f} -> {new_sl:.3f} ok={ok}")


def run(dry_run: bool, db_path: str) -> None:
    log.info("Connecting to MT5...")
    connect_mt5()
    symbol = resolve_symbol(list(EXECUTION.symbol_candidates))
    log.info(f"Resolved symbol: {symbol}")

    if dry_run:
        client = None
        log.warning("DRY RUN — no orders will be sent. Decisions will be logged only.")
    else:
        from execution.mt5_client_impl import MT5Client
        client = MT5Client(symbol=symbol, magic_number=EXECUTION.magic_number)
        log.warning("LIVE MODE — sending real orders sized from account equity.")
        time.sleep(5)

    risk_gate = RiskGate(RISK)
    needed = max(ICHIMOKU.senkou_b_period, ICHIMOKU.kijun_period, ICHIMOKU.tenkan_period) + ICHIMOKU.displacement
    bars_needed = needed + 5
    mtf_bars_needed = (needed + 5) * ICHIMOKU.mtf_resample_factor if ICHIMOKU.require_mtf_alignment else bars_needed
    fetch_count = max(bars_needed, mtf_bars_needed)
    last_bar_time = None

    log.info("Entering poll loop. Ctrl+C to stop.")
    try:
        while True:
            bars = get_closed_bars(symbol, EXECUTION.timeframe, fetch_count)
            if len(bars) < bars_needed:
                log.info(f"Not enough history yet: {len(bars)}/{bars_needed} bars")
                time.sleep(EXECUTION.poll_interval_seconds)
                continue

            if ICHIMOKU.use_kijun_trailing_stop and not dry_run:
                try:
                    _manage_trailing_stop(client, bars)
                except Exception:
                    log.exception("trailing stop management failed — leaving existing SL in place")

            latest = bars[-1]
            if last_bar_time == latest["time"]:
                time.sleep(EXECUTION.poll_interval_seconds)
                continue
            last_bar_time = latest["time"]

            bar_id = _bar_id(symbol, latest)
            if has_decision(db_path, bar_id):
                time.sleep(EXECUTION.poll_interval_seconds)
                continue

            highs = [float(b["high"]) for b in bars]
            lows = [float(b["low"]) for b in bars]
            closes = [float(b["close"]) for b in bars]
            snap = compute_ichimoku(
                highs, lows, closes,
                tenkan_period=ICHIMOKU.tenkan_period, kijun_period=ICHIMOKU.kijun_period,
                senkou_b_period=ICHIMOKU.senkou_b_period, displacement=ICHIMOKU.displacement,
            )
            if snap is None:
                time.sleep(EXECUTION.poll_interval_seconds)
                continue

            higher_tf_snap = None
            if ICHIMOKU.require_mtf_alignment:
                resampled = resample_bars(bars, ICHIMOKU.mtf_resample_factor)
                if resampled:
                    higher_tf_snap = compute_ichimoku(
                        [b["high"] for b in resampled], [b["low"] for b in resampled], [b["close"] for b in resampled],
                        tenkan_period=ICHIMOKU.tenkan_period, kijun_period=ICHIMOKU.kijun_period,
                        senkou_b_period=ICHIMOKU.senkou_b_period, displacement=ICHIMOKU.displacement,
                    )

            if dry_run:
                atr_pips = (max(float(b["high"]) for b in bars[-15:]) - min(float(b["low"]) for b in bars[-15:])) / 0.10
                spread_pips = 3.0
                account = AccountState(equity=10_000, balance=10_000, open_positions=0,
                                        daily_pnl_pct=0.0, weekly_pnl_pct=0.0, consecutive_losses=0)
            else:
                atr_pips = client.get_atr_pips(bars, EXECUTION.atr_lookback_bars)
                spread_pips = client.get_spread_pips()
                info = client.get_account_info()
                account = AccountState(
                    equity=info.equity, balance=info.balance, open_positions=info.open_positions,
                    daily_pnl_pct=client.realized_pnl_pct(timedelta(days=1)),
                    weekly_pnl_pct=client.realized_pnl_pct(timedelta(days=7)),
                    consecutive_losses=client.recent_consecutive_losses(),
                    time_since_last_loss=client.time_since_last_loss(),
                )

            intent = propose(snap, atr_pips, pip_size=0.10, cfg=ICHIMOKU, risk_cfg=RISK,
                              higher_tf_snap=higher_tf_snap)
            if intent is None:
                log_decision(db_path, bar_id, None, False, "no signal this bar", None)
                time.sleep(EXECUTION.poll_interval_seconds)
                continue

            now = datetime.now(timezone.utc)
            decision = risk_gate.evaluate(intent, spread_pips, account, now=now)
            log.info(f"[{bar_id}] {intent.direction.value} -> approved={decision.approved} reason={decision.reason}")

            if dry_run or not decision.approved:
                log_decision(db_path, bar_id, intent, decision.approved, decision.reason, None)
                time.sleep(EXECUTION.poll_interval_seconds)
                continue

            lot_size = client.lots_from_risk(intent, decision)
            result = client.place_market_order(intent, lot_size, bar_id)
            log.info(f"Execution: success={result.success} message={result.message}")
            log_decision(db_path, bar_id, intent, True, decision.reason, result.order_id)

            time.sleep(EXECUTION.poll_interval_seconds)

    except KeyboardInterrupt:
        log.info("Shutdown requested, exiting cleanly.")
    except Exception:
        log.exception("Trading loop crashed")
        raise
