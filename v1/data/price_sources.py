"""MT5 connection + bar/tick adapters."""
from __future__ import annotations
import os
import time
from datetime import timedelta
import MetaTrader5 as mt5


def connect_mt5() -> None:
    """Credentials come from the environment (loaded from .env by main.py before
    this is ever called) — never hardcoded here. MT5_PATH points at a specific
    terminal installation (e.g. C:/MT5_Master/terminal64.exe) so this can target
    a terminal other than whatever the user's own default install is; MT5_LOGIN/
    PASSWORD/SERVER log into a specific account on it. If none of these are set,
    falls back to attaching to whatever terminal is already running and logged
    in — the original, credential-less behavior."""
    kwargs = {}
    path = os.environ.get("MT5_PATH")
    if path:
        kwargs["path"] = path
    login = os.environ.get("MT5_LOGIN")
    password = os.environ.get("MT5_PASSWORD")
    server = os.environ.get("MT5_SERVER")
    if login and password and server:
        kwargs["login"] = int(login)
        kwargs["password"] = password
        kwargs["server"] = server

    if not mt5.initialize(**kwargs):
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


_TIMEFRAMES = {
    "M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15, "H1": mt5.TIMEFRAME_H1,
}


def get_closed_bars(symbol: str, timeframe: str, count: int) -> list:
    """Returns the last `count` CLOSED bars — the currently-forming bar (index 0
    in MT5's copy_rates_from_pos, since it counts back from "now") is always
    dropped, so every Ichimoku line is computed on completed candles only."""
    tf = _TIMEFRAMES[timeframe]
    rates = mt5.copy_rates_from_pos(symbol, tf, 1, count)  # start=1 skips the forming bar
    if rates is None:
        return []
    return list(rates)
