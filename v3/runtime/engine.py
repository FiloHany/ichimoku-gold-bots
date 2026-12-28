"""Live Ichimoku v3 trading loop — v1's loop, evaluated once per closed M5 bar."""
from __future__ import annotations
import logging
import time
from datetime import timedelta

from config.settings import RISK, EXECUTION, ICHIMOKU, PIP_SIZE
from domain.atr import range_atr_pips
from domain.ichimoku import compute_ichimoku
from domain.strategy import propose
from risk.risk_gate import RiskGate, AccountState
from data.price_sources import connect_mt5, resolve_symbol, get_closed_bars
from state.db import log_decision, has_decision

log = logging.getLogger("ichimoku_v3_orchestrator")


def _bar_id(symbol: str, bar) -> str:
    # The closed bar's own timestamp is a stable, unique key per symbol+timeframe —
    # exactly one decision is ever made per closed bar, restart-proof via has_decision().
    return f"{symbol}-{EXECUTION.timeframe}-{int(bar['time'])}"


def run(dry_run: bool, db_path: str) -> None:
    log.info(f"Ichimoku v3 — timeframe {EXECUTION.timeframe}, magic {EXECUTION.magic_number}")
    log.info("Connecting to MT5...")
    connect_mt5(live=not dry_run)
    symbol = resolve_symbol(list(EXECUTION.symbol_candidates))
    log.info(f"Resolved symbol: {symbol}")

    if dry_run:
        client = None
        log.warning("DRY RUN — no orders will be sent. Decisions will be logged only.")
    else:
        from execution.mt5_client_impl import MT5Client
        client = MT5Client(symbol=symbol, magic_number=EXECUTION.magic_number)
        info = client.get_account_info()
        log.warning(f"LIVE MODE — account {info.login} on {info.server}, sizing per config/volume.py.")
        time.sleep(5)

    risk_gate = RiskGate(RISK)
    bars_needed = max(ICHIMOKU.senkou_b_period, ICHIMOKU.kijun_period, ICHIMOKU.tenkan_period) + ICHIMOKU.displacement + 5
    last_bar_time = None

    log.info("Entering poll loop. Ctrl+C to stop.")
    try:
        while True:
            bars = get_closed_bars(symbol, EXECUTION.timeframe, bars_needed)
            if len(bars) < bars_needed:
                log.info(f"Not enough history yet: {len(bars)}/{bars_needed} bars")
                time.sleep(EXECUTION.poll_interval_seconds)
                continue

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

            atr_pips = range_atr_pips(bars, EXECUTION.atr_lookback_bars, PIP_SIZE)
            if dry_run:
                spread_pips = 3.0
                account = AccountState(equity=10_000, balance=10_000, open_positions=0,
                                        daily_pnl_pct=0.0, weekly_pnl_pct=0.0, consecutive_losses=0)
            else:
                spread_pips = client.get_spread_pips()
                info = client.get_account_info()
                account = AccountState(
                    equity=info.equity, balance=info.balance, open_positions=info.open_positions,
                    daily_pnl_pct=client.realized_pnl_pct(timedelta(days=1)),
                    weekly_pnl_pct=client.realized_pnl_pct(timedelta(days=7)),
                    consecutive_losses=client.recent_consecutive_losses(),
                    time_since_last_loss=client.time_since_last_loss(),
                )

            intent = propose(snap, atr_pips, pip_size=PIP_SIZE, cfg=ICHIMOKU, risk_cfg=RISK)
            if intent is None:
                log_decision(db_path, bar_id, None, False, "no signal this bar", None)
                time.sleep(EXECUTION.poll_interval_seconds)
                continue

            decision = risk_gate.evaluate(intent, spread_pips, account)
            log.info(f"[{bar_id}] {intent.direction.value} sl={intent.sl_pips:.1f}p tp={intent.tp_pips:.1f}p "
                     f"-> approved={decision.approved} reason={decision.reason}")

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
