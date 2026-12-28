"""Concrete MT5 execution client. Lot size is always equity-risk / (SL pips x pip value)."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import MetaTrader5 as mt5
from execution.sizing import resolve_lot_size
from domain.trade_intent import TradeIntent, Direction
from config.volume import VOLUME
from data.price_sources import get_server_utc_offset

# Gold's $0.10 convention — this project is XAUUSD-only by default (symbol
# resolved from config.settings.EXECUTION.symbol_candidates), so a single pip
# size is correct here unlike the multi-instrument news system.
PIP_SIZE = 0.10


@dataclass(frozen=True)
class ExecutionResult:
    success: bool
    order_id: int | None
    filled_price: float | None
    message: str


@dataclass(frozen=True)
class AccountInfo:
    equity: float
    balance: float
    open_positions: int
    login: int = 0
    server: str = ""
    currency: str = "USD"


class MT5Client:
    def __init__(self, symbol: str, magic_number: int):
        self.symbol = symbol
        self.magic_number = magic_number

    def get_account_info(self) -> AccountInfo:
        info = mt5.account_info()
        if info is None:
            raise RuntimeError(f"account_info() failed: {mt5.last_error()}")
        positions = mt5.positions_get(symbol=self.symbol) or ()
        return AccountInfo(
            equity=float(info.equity), balance=float(info.balance),
            open_positions=len(positions), login=int(info.login),
            server=str(info.server), currency=str(info.currency),
        )

    def get_tick(self) -> tuple[float, float, float]:
        tick = mt5.symbol_info_tick(self.symbol)
        if tick is None:
            raise RuntimeError(f"no tick: {mt5.last_error()}")
        return float(tick.bid), float(tick.ask), float((tick.bid + tick.ask) / 2)

    def get_spread_pips(self) -> float:
        bid, ask, _ = self.get_tick()
        return (ask - bid) / PIP_SIZE

    def get_atr_pips(self, bars: list, lookback: int) -> float | None:
        if len(bars) < lookback + 1:
            return None
        window = bars[-lookback:]
        highs = [b["high"] for b in window]
        lows = [b["low"] for b in window]
        return (max(highs) - min(lows)) / PIP_SIZE

    def realized_pnl_pct(self, lookback: timedelta) -> float:
        info = mt5.account_info()
        if info is None or not info.equity:
            return 0.0
        offset = get_server_utc_offset(self.symbol)
        now_server = datetime.now(timezone.utc) + offset
        deals = mt5.history_deals_get(now_server - lookback, now_server)
        if not deals:
            return 0.0
        pnl = 0.0
        for d in deals:
            if getattr(d, "magic", 0) != self.magic_number:
                continue
            pnl += float(getattr(d, "profit", 0) or 0)
            pnl += float(getattr(d, "swap", 0) or 0)
            pnl += float(getattr(d, "commission", 0) or 0)
        return (pnl / info.balance * 100.0) if info.balance else 0.0

    def _closed_deals_newest_first(self, lookback: timedelta) -> list:
        offset = get_server_utc_offset(self.symbol)
        now_server = datetime.now(timezone.utc) + offset
        deals = mt5.history_deals_get(now_server - lookback, now_server) or ()
        closes = [
            d for d in deals
            if getattr(d, "magic", 0) == self.magic_number and getattr(d, "entry", None) == mt5.DEAL_ENTRY_OUT
        ]
        closes.sort(key=lambda d: d.time, reverse=True)
        return closes

    def recent_consecutive_losses(self) -> int:
        count = 0
        for d in self._closed_deals_newest_first(timedelta(days=14)):
            if float(d.profit) < 0:
                count += 1
            else:
                break
        return count

    def time_since_last_loss(self) -> timedelta | None:
        """None means no losing streak is in progress (most recent close was a
        win, or there's no history) — the kill switch's cooldown check treats
        that as "not applicable", not as "cooldown already satisfied"."""
        closes = self._closed_deals_newest_first(timedelta(days=14))
        if not closes or float(closes[0].profit) >= 0:
            return None
        offset = get_server_utc_offset(self.symbol)
        last_loss_time_utc = datetime.fromtimestamp(closes[0].time, tz=timezone.utc) - offset
        return datetime.now(timezone.utc) - last_loss_time_utc

    def lots_from_risk(self, intent: TradeIntent, decision) -> float:
        """`decision` is a risk.risk_gate.RiskDecision — carries both the sizing
        mode and whichever of risk_amount/static_lots applies, so static vs
        dynamic sizing can never be decided differently here than in the gate."""
        info = mt5.symbol_info(self.symbol)
        contract = float(info.trade_contract_size) if info else 100.0
        step = float(info.volume_step) if info else 0.01
        vmin = max(float(info.volume_min) if info else VOLUME.min_lot, VOLUME.min_lot)
        vmax = min(float(info.volume_max) if info else VOLUME.max_lot, VOLUME.max_lot)
        return resolve_lot_size(
            decision, intent, contract_size=contract,
            pip_size=PIP_SIZE, volume_min=vmin, volume_max=vmax, volume_step=step,
        )

    def place_market_order(self, intent: TradeIntent, lot_size: float, event_id: str) -> ExecutionResult:
        if lot_size <= 0:
            return ExecutionResult(False, None, None, "lot size is 0 — risk too small for this SL")
        tick = mt5.symbol_info_tick(self.symbol)
        if tick is None:
            return ExecutionResult(False, None, None, f"no tick data: {mt5.last_error()}")

        is_long = intent.direction == Direction.LONG
        price = tick.ask if is_long else tick.bid
        sl = price - intent.sl_pips * PIP_SIZE if is_long else price + intent.sl_pips * PIP_SIZE
        tp = price + intent.tp_pips * PIP_SIZE if is_long else price - intent.tp_pips * PIP_SIZE

        filling = mt5.ORDER_FILLING_IOC
        info = mt5.symbol_info(self.symbol)
        if info is not None:
            filling_mode = getattr(info, "filling_mode", 0)
            if filling_mode & 1:
                filling = mt5.ORDER_FILLING_FOK
            elif filling_mode & 2:
                filling = mt5.ORDER_FILLING_IOC

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": self.symbol,
            "volume": lot_size,
            "type": mt5.ORDER_TYPE_BUY if is_long else mt5.ORDER_TYPE_SELL,
            "price": price,
            "sl": sl,
            "tp": tp,
            "magic": self.magic_number,
            "comment": f"ichimoku-{event_id[:16]}"[:24],
            "type_filling": filling,
        }
        result = mt5.order_send(request)
        if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
            msg = getattr(result, "comment", str(mt5.last_error())) if result else str(mt5.last_error())
            return ExecutionResult(False, None, None, f"order failed: {msg}")
        return ExecutionResult(True, int(result.order), float(result.price), f"filled lots={lot_size}")

    def open_positions(self) -> list:
        """Raw MT5 position objects for this symbol+magic — used by the Kijun
        trailing-stop manager to find what it owns without touching anything
        another system (or a human) opened on this same account."""
        positions = mt5.positions_get(symbol=self.symbol) or ()
        return [p for p in positions if p.magic == self.magic_number]

    def modify_position_sl(self, ticket: int, new_sl: float, keep_tp: float) -> bool:
        """Moves a position's stop loss — the trailing mechanism's only write
        path. Never widens the stop; callers are responsible for only calling
        this with a MORE favorable level (ratchet, never loosen)."""
        request = {
            "action": mt5.TRADE_ACTION_SLTP,
            "position": ticket,
            "symbol": self.symbol,
            "sl": new_sl,
            "tp": keep_tp,
        }
        result = mt5.order_send(request)
        return result is not None and result.retcode == mt5.TRADE_RETCODE_DONE
