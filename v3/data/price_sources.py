"""MT5 connection + bar/tick adapters."""
from __future__ import annotations
import os
import time
from datetime import timedelta
import MetaTrader5 as mt5


def connect_mt5(live: bool) -> None:
    """Credentials come from .env (loaded by main.py) — never hardcoded here.

    Live mode refuses to run without a full MT5_PATH/LOGIN/PASSWORD/SERVER,
    because v1's fallback (attach to whatever terminal is open) would trade on
    another system's account.

    It also refuses when the terminal at MT5_PATH is already logged into a
    different account: mt5.initialize(login=...) would silently switch that
    terminal's account out from under whatever else trades on it (e.g. v1 on
    C:\\MT5_Master).

    Dry run and backtests only read prices, so they attach without logging in
    (MT5_PATH alone, or the default terminal) and never switch any account."""
    path = os.environ.get("MT5_PATH")
    login = os.environ.get("MT5_LOGIN")
    password = os.environ.get("MT5_PASSWORD")
    server = os.environ.get("MT5_SERVER")
    has_credentials = bool(path and login and password and server)

    if live and not has_credentials:
        raise RuntimeError(
            "Live mode needs MT5_PATH, MT5_LOGIN, MT5_PASSWORD and MT5_SERVER in .env "
            "(see .env.example) — refusing to attach to whatever terminal happens to be open."
        )

    if not has_credentials:
        kwargs = {"path": path} if path else {}
        if not mt5.initialize(**kwargs):
            raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}")
        return

    if mt5.initialize(path=path):
        current = mt5.account_info()
        mt5.shutdown()
        if current is not None and current.login and current.login != int(login):
            raise RuntimeError(
                f"Terminal at {path} is logged into account {current.login}, not {login}. "
                "Logging in here would switch that terminal's account. Point MT5_PATH at a "
                "dedicated terminal install for this system."
            )

    if not mt5.initialize(path=path, login=int(login), password=password, server=server):
        raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}")


def resolve_symbol(candidates: list[str]) -> str:
    for name in candidates:
        info = mt5.symbol_info(name)
        if info is not None:
            if not info.visible:
                mt5.symbol_select(name, True)
            return name
    all_syms = [s.name for s in mt5.symbols_get() if "XAU" in s.name.upper() or "GOLD" in s.name.upper()]
    raise ValueError(f"None of {candidates} found. Gold-like symbols on this broker: {all_syms}")


def get_server_utc_offset(symbol: str) -> timedelta:
    """MT5 bar/tick timestamps are expressed in the broker's SERVER clock, not
    true UTC — confirmed on this broker to be UTC+3, but computed dynamically
    here rather than hardcoded since that can shift with the broker's own DST."""
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        return timedelta(0)
    delta_hours = round((tick.time - time.time()) / 3600)
    return timedelta(hours=delta_hours)


TIMEFRAMES = {
    "M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15, "H1": mt5.TIMEFRAME_H1,
}


def get_closed_bars(symbol: str, timeframe: str, count: int) -> list:
    """Returns the last `count` CLOSED bars — the currently-forming bar (index 0
    in MT5's copy_rates_from_pos, since it counts back from "now") is always
    dropped, so every Ichimoku line is computed on completed candles only."""
    tf = TIMEFRAMES[timeframe]
    rates = mt5.copy_rates_from_pos(symbol, tf, 1, count)  # start=1 skips the forming bar
    if rates is None:
        return []
    return list(rates)
