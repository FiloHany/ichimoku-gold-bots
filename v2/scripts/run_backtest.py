"""
Pulls real MT5 history and runs the backtest engine against it — same strategy
code as the live system. No synthetic data.

    python scripts/run_backtest.py --timeframe M1
    python scripts/run_backtest.py --timeframe M15 --years 3
"""
from __future__ import annotations
import argparse
import json
import os
import sys
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import MetaTrader5 as mt5

from data.price_sources import connect_mt5, resolve_symbol
from config.settings import EXECUTION, ICHIMOKU, RISK
from backtest.engine import run_backtest

_TF = {"M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5, "M15": mt5.TIMEFRAME_M15, "H1": mt5.TIMEFRAME_H1}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeframe", choices=list(_TF), default="M1")
    parser.add_argument("--years", type=float, default=None, help="limit to the most recent N years, if the data goes back further")
    parser.add_argument("--starting-equity", type=float, default=10_000.0)
    args = parser.parse_args()

    connect_mt5()
    symbol = resolve_symbol(list(EXECUTION.symbol_candidates))
    mt5.symbol_select(symbol, True)

    rates = mt5.copy_rates_from_pos(symbol, _TF[args.timeframe], 0, 99_999)
    if rates is None or len(rates) == 0:
        raise SystemExit(f"No data returned for {symbol} {args.timeframe}: {mt5.last_error()}")

    if args.years is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=args.years * 365.25)
        rates = [r for r in rates if datetime.fromtimestamp(int(r["time"]), tz=timezone.utc) >= cutoff]

    earliest = datetime.fromtimestamp(int(rates[0]["time"]), tz=timezone.utc)
    latest = datetime.fromtimestamp(int(rates[-1]["time"]), tz=timezone.utc)
    span_days = (latest - earliest).days

    print(f"=== {symbol} {args.timeframe} backtest ===")
    print(f"bars: {len(rates)}  range: {earliest.date()} -> {latest.date()}  ({span_days} days)")
    print()

    result = run_backtest(
        list(rates), ICHIMOKU, RISK, starting_equity=args.starting_equity,
        contract_size=100.0, atr_lookback_bars=EXECUTION.atr_lookback_bars,
    )
    summary = result.summary()
    summary["symbol"] = symbol
    summary["timeframe"] = args.timeframe
    summary["data_range"] = f"{earliest.date()} to {latest.date()}"
    summary["data_span_days"] = span_days

    print(json.dumps(summary, indent=2))

    out_path = f"backtest_result_{args.timeframe}.json"
    with open(out_path, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved: {out_path}")


if __name__ == "__main__":
    main()
