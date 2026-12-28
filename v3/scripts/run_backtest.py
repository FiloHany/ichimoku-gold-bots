"""
Pulls real MT5 history and runs the backtest engine against it — same strategy
code as the live system. No synthetic data. Read-only: attaches to the terminal
without logging in (see data.price_sources.connect_mt5).

    python scripts/run_backtest.py                      # M5, all history the terminal has
    python scripts/run_backtest.py --days 100           # M5, most recent 100 days
    python scripts/run_backtest.py --timeframe M1 --days 100
        # v1's own timeframe through this same engine, for a like-for-like comparison
    python scripts/run_backtest.py --v1-fills
        # v1's fill model: no spread, no gap fills, no swap

Costs charged by default: the entry bar's spread, gap fills at the bar open
when price jumps past SL/TP, and the broker's overnight swap read live from
symbol_info (points per lot per night, triple on the broker's triple day).
"""
from __future__ import annotations
import argparse
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))

from dotenv import load_dotenv

load_dotenv(PROJECT_DIR / ".env")

import MetaTrader5 as mt5

from data.price_sources import connect_mt5, resolve_symbol, TIMEFRAMES
from config.settings import EXECUTION, ICHIMOKU, RISK
from backtest.engine import run_backtest

MAX_BARS = 99_999  # MT5 refuses larger single requests on this terminal


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeframe", choices=list(TIMEFRAMES), default=EXECUTION.timeframe)
    parser.add_argument("--days", type=float, default=None, help="limit to the most recent N days")
    parser.add_argument("--years", type=float, default=None, help="limit to the most recent N years")
    parser.add_argument("--starting-equity", type=float, default=10_000.0)
    parser.add_argument("--v1-fills", action="store_true",
                        help="v1's fill model: no spread, no gap fills, no swap")
    args = parser.parse_args()

    connect_mt5(live=False)
    try:
        symbol = resolve_symbol(list(EXECUTION.symbol_candidates))
        mt5.symbol_select(symbol, True)
        # start=1 skips the still-forming bar, exactly as the live loop does
        rates = mt5.copy_rates_from_pos(symbol, TIMEFRAMES[args.timeframe], 1, MAX_BARS)
        if rates is None or len(rates) == 0:
            raise SystemExit(f"No data returned for {symbol} {args.timeframe}: {mt5.last_error()}")
        info = mt5.symbol_info(symbol)
    finally:
        mt5.shutdown()

    days = args.days if args.days is not None else (args.years * 365.25 if args.years is not None else None)
    if days is not None:
        cutoff = datetime.fromtimestamp(int(rates[-1]["time"]), tz=timezone.utc) - timedelta(days=days)
        rates = [r for r in rates if datetime.fromtimestamp(int(r["time"]), tz=timezone.utc) >= cutoff]

    earliest = datetime.fromtimestamp(int(rates[0]["time"]), tz=timezone.utc)
    latest = datetime.fromtimestamp(int(rates[-1]["time"]), tz=timezone.utc)
    span_days = (latest - earliest).days

    print(f"=== Ichimoku v3 | {symbol} {args.timeframe} backtest ===")
    print(f"bars: {len(rates)}  range: {earliest.date()} -> {latest.date()}  ({span_days} days)")
    print()

    costs = not args.v1_fills
    swap_in_points = info is not None and info.swap_mode == mt5.SYMBOL_SWAP_MODE_POINTS
    if costs and not swap_in_points:
        print(f"WARNING: swap_mode={getattr(info, 'swap_mode', None)} is not points; swap not charged")
    swap_long = float(info.swap_long) if costs and swap_in_points else 0.0
    swap_short = float(info.swap_short) if costs and swap_in_points else 0.0
    # MT5 counts days from Sunday=0; Python from Monday=0
    triple_day = (int(info.swap_rollover3days) - 1) % 7 if info is not None else 2

    result = run_backtest(
        list(rates), ICHIMOKU, RISK, starting_equity=args.starting_equity,
        contract_size=float(info.trade_contract_size) if info else 100.0,
        atr_lookback_bars=EXECUTION.atr_lookback_bars,
        point=float(info.point) if info else 0.01,
        charge_spread=costs, gap_fills=costs,
        swap_long_points=swap_long, swap_short_points=swap_short, triple_swap_weekday=triple_day,
    )
    summary = result.summary()
    summary["symbol"] = symbol
    summary["timeframe"] = args.timeframe
    summary["costs"] = (
        f"spread + gap fills + swap (long {swap_long} / short {swap_short} points per lot per night)"
        if costs else "none (v1 fill model)"
    )
    summary["data_range"] = f"{earliest.date()} to {latest.date()}"
    summary["data_span_days"] = span_days
    summary["bars_loaded"] = len(rates)

    print(json.dumps(summary, indent=2))

    suffix = args.timeframe + (f"_{int(days)}d" if days is not None else "") + ("_v1fills" if args.v1_fills else "")
    out_path = PROJECT_DIR / f"backtest_result_{suffix}.json"
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    trades_path = PROJECT_DIR / f"backtest_trades_{suffix}.json"
    trades_path.write_text(json.dumps([
        {
            "direction": t.direction, "entry_time": t.entry_time.isoformat(),
            "exit_time": t.exit_time.isoformat() if t.exit_time else None,
            "entry": round(t.entry_price, 2), "sl": round(t.sl_price, 2), "tp": round(t.tp_price, 2),
            "lots": t.lots, "exit_reason": t.exit_reason, "gap_fill": t.gap_fill,
            "exit": None if t.exit_price is None else round(t.exit_price, 2),
            "spread_pips": round(t.spread_pips, 1), "swap": round(t.swap, 2),
            "gross_pnl": None if t.gross_pnl is None else round(t.gross_pnl, 2),
            "pnl": None if t.pnl is None else round(t.pnl, 2), "bars_held": t.bars_held,
        }
        for t in result.trades
    ], indent=1), encoding="utf-8")
    print(f"\nSaved: {out_path.name}, {trades_path.name}")


if __name__ == "__main__":
    main()
