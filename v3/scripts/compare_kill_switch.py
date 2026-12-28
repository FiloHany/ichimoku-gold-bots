"""Runs the same real M5 history through several kill-switch configurations
to show the effect of each, side by side. Read-only MT5 attach.

    python scripts/compare_kill_switch.py
"""
from __future__ import annotations
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))

from dotenv import load_dotenv

load_dotenv(PROJECT_DIR / ".env")

import MetaTrader5 as mt5
from data.price_sources import connect_mt5, resolve_symbol, TIMEFRAMES
from config.settings import EXECUTION, ICHIMOKU, RISK
from config.kill_switch import KillSwitchConfig
from backtest.engine import run_backtest

connect_mt5(live=False)
try:
    symbol = resolve_symbol(list(EXECUTION.symbol_candidates))
    mt5.symbol_select(symbol, True)
    rates = mt5.copy_rates_from_pos(symbol, TIMEFRAMES[EXECUTION.timeframe], 1, 99_999)
finally:
    mt5.shutdown()
if rates is None or len(rates) == 0:
    raise SystemExit(f"No {EXECUTION.timeframe} data for {symbol}")
bars = list(rates)

variants = {
    "reset_mode=none (permanent once tripped)": KillSwitchConfig(enabled=True, reset_mode="none"),
    "default (cooldown=240min)": KillSwitchConfig(enabled=True, reset_mode="cooldown", cooldown_minutes=240),
    "shorter cooldown=60min": KillSwitchConfig(enabled=True, reset_mode="cooldown", cooldown_minutes=60),
    "kill switch fully disabled": KillSwitchConfig(enabled=False),
}

data_end = datetime.fromtimestamp(int(bars[-1]["time"]), tz=timezone.utc)
for label, ks in variants.items():
    result = run_backtest(bars, ICHIMOKU, RISK, starting_equity=10_000.0, contract_size=100.0,
                           atr_lookback_bars=EXECUTION.atr_lookback_bars, kill_switch_cfg=ks)
    s = result.summary()
    last_activity = result.trades[-1].entry_time if result.trades else None
    locked_days = (data_end - last_activity).days if last_activity else None
    print(f"=== {label} ===")
    print(f"  trades={s['total_trades']} win_rate={s['win_rate_pct']}% total_pnl=${s['total_pnl']} "
          f"return={s['return_pct']}% profit_factor={s['profit_factor']} max_dd={s['max_drawdown_pct']}%")
    print(f"  last trade activity: {last_activity.date() if last_activity else 'none'}  "
          f"| days silent after that, through data end: {locked_days}")
    print()
