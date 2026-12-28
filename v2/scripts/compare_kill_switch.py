"""Runs the same real M15/3-year data through three kill-switch configurations
to show the actual effect of the new reset mechanism, side by side."""
from __future__ import annotations
import sys, os
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import MetaTrader5 as mt5
from data.price_sources import connect_mt5, resolve_symbol
from config.settings import EXECUTION, ICHIMOKU, RISK
from config.kill_switch import KillSwitchConfig
from backtest.engine import run_backtest

connect_mt5()
symbol = resolve_symbol(list(EXECUTION.symbol_candidates))
mt5.symbol_select(symbol, True)

rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M15, 0, 99_999)
cutoff = datetime.now(timezone.utc) - timedelta(days=3 * 365.25)
rates = [r for r in rates if datetime.fromtimestamp(int(r["time"]), tz=timezone.utc) >= cutoff]
bars = list(rates)

variants = {
    "OLD behavior (reset_mode=none, i.e. permanent)": KillSwitchConfig(enabled=True, reset_mode="none"),
    "NEW default (cooldown=240min)": KillSwitchConfig(enabled=True, reset_mode="cooldown", cooldown_minutes=240),
    "NEW, shorter cooldown=60min": KillSwitchConfig(enabled=True, reset_mode="cooldown", cooldown_minutes=60),
    "Kill switch fully disabled": KillSwitchConfig(enabled=False),
}

for label, ks in variants.items():
    result = run_backtest(bars, ICHIMOKU, RISK, starting_equity=10_000.0, contract_size=100.0,
                           atr_lookback_bars=EXECUTION.atr_lookback_bars, kill_switch_cfg=ks)
    s = result.summary()
    last_activity = result.trades[-1].entry_time if result.trades else None
    data_end = datetime.fromtimestamp(int(bars[-1]["time"]), tz=timezone.utc)
    locked_days = (data_end - last_activity).days if last_activity else None
    print(f"=== {label} ===")
    print(f"  trades={s['total_trades']} win_rate={s['win_rate_pct']}% total_pnl=${s['total_pnl']} "
          f"return={s['return_pct']}% profit_factor={s['profit_factor']} max_dd={s['max_drawdown_pct']}%")
    print(f"  last trade activity: {last_activity.date() if last_activity else 'none'}  "
          f"| days silent after that, through data end: {locked_days}")
    print()
