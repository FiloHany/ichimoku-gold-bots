"""
Backtest engine — replays real historical bars through the SAME strategy code
the live system runs (domain.ichimoku, domain.strategy, risk.risk_gate), not a
reimplementation. Bar-close methodology throughout:

- Ichimoku is computed on bars[:i+1] (everything up to and including the current
  closed bar) at each step, exactly like the live loop only ever sees closed bars.
- Entry is simulated at the signal bar's CLOSE — the best approximation available
  from OHLC bars alone; real fills would be at the next tick, which is a few
  seconds later in live trading. This is a standard bar-backtest approximation,
  not tick-accurate, and is stated here rather than silently assumed.
- SL/TP are checked bar-by-bar against high/low. If a single bar's range would
  have touched BOTH levels, SL is assumed hit first (the conservative assumption
  — OHLC bars can't resolve which happened first within the bar).
- Only one open position at a time, matching RiskConfig.max_concurrent_positions
  enforced live — a new signal while a trade is open is simply not actioned.
- Kill switch and daily/weekly loss caps are enforced exactly as RiskGate does
  live, tracked from the simulated running equity curve.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta

from domain.ichimoku import compute_ichimoku
from domain.strategy import propose
from domain.trade_intent import Direction
from domain.resample import resample_bars
from domain.trailing import next_trailing_sl
from risk.risk_gate import RiskGate, AccountState
from execution.sizing import resolve_lot_size, pip_value_per_lot
from config.settings import IchimokuConfig, RiskConfig, SessionFilterConfig
from config.kill_switch import KillSwitchConfig, KILL_SWITCH
from config.volume import VolumeConfig, VOLUME

PIP_SIZE = 0.10  # XAUUSD convention used throughout this project


@dataclass
class Trade:
    direction: str
    entry_time: datetime
    entry_price: float
    sl_price: float
    tp_price: float
    lots: float
    exit_time: datetime | None = None
    exit_price: float | None = None
    exit_reason: str | None = None  # "tp" | "sl" | "eod"
    pnl: float | None = None
    bars_held: int = 0


@dataclass
class BacktestResult:
    trades: list[Trade] = field(default_factory=list)
    rejections: dict[str, int] = field(default_factory=dict)
    equity_curve: list[tuple[datetime, float]] = field(default_factory=list)
    starting_equity: float = 0.0
    ending_equity: float = 0.0
    bars_evaluated: int = 0

    @property
    def closed_trades(self) -> list[Trade]:
        return [t for t in self.trades if t.pnl is not None]

    def summary(self) -> dict:
        closed = self.closed_trades
        n = len(closed)
        wins = [t for t in closed if t.pnl > 0]
        losses = [t for t in closed if t.pnl <= 0]
        gross_profit = sum(t.pnl for t in wins)
        gross_loss = -sum(t.pnl for t in losses)
        total_pnl = sum(t.pnl for t in closed)

        peak = self.starting_equity
        max_dd = 0.0
        max_dd_pct = 0.0
        for _, eq in self.equity_curve:
            peak = max(peak, eq)
            dd = peak - eq
            dd_pct = (dd / peak * 100.0) if peak else 0.0
            max_dd = max(max_dd, dd)
            max_dd_pct = max(max_dd_pct, dd_pct)

        # Longest consecutive win/loss streaks, in trade order.
        longest_win_streak = longest_loss_streak = cur_win = cur_loss = 0
        for t in closed:
            if t.pnl > 0:
                cur_win += 1; cur_loss = 0
            else:
                cur_loss += 1; cur_win = 0
            longest_win_streak = max(longest_win_streak, cur_win)
            longest_loss_streak = max(longest_loss_streak, cur_loss)

        avg_bars_held = sum(t.bars_held for t in closed) / n if n else 0.0

        return {
            "bars_evaluated": self.bars_evaluated,
            "total_trades": n,
            "wins": len(wins),
            "losses": len(losses),
            "win_rate_pct": round(len(wins) / n * 100.0, 2) if n else 0.0,
            "starting_equity": round(self.starting_equity, 2),
            "ending_equity": round(self.ending_equity, 2),
            "total_pnl": round(total_pnl, 2),
            "return_pct": round((self.ending_equity - self.starting_equity) / self.starting_equity * 100.0, 2) if self.starting_equity else 0.0,
            "avg_win": round(gross_profit / len(wins), 2) if wins else 0.0,
            "avg_loss": round(-gross_loss / len(losses), 2) if losses else 0.0,
            "expectancy_per_trade": round(total_pnl / n, 2) if n else 0.0,
            "profit_factor": round(gross_profit / gross_loss, 2) if gross_loss else (float("inf") if gross_profit else 0.0),
            "largest_win": round(max((t.pnl for t in wins), default=0.0), 2),
            "largest_loss": round(min((t.pnl for t in losses), default=0.0), 2),
            "max_drawdown": round(max_dd, 2),
            "max_drawdown_pct": round(max_dd_pct, 2),
            "longest_win_streak": longest_win_streak,
            "longest_loss_streak": longest_loss_streak,
            "avg_bars_held": round(avg_bars_held, 1),
            "rejections": dict(self.rejections),
        }


def run_backtest(
    bars: list,
    ichimoku_cfg: IchimokuConfig,
    risk_cfg: RiskConfig,
    starting_equity: float,
    contract_size: float = 100.0,
    atr_lookback_bars: int = 14,
    kill_switch_cfg: KillSwitchConfig | None = None,
    volume_cfg: VolumeConfig | None = None,
    session_cfg: SessionFilterConfig | None = None,
) -> BacktestResult:
    kill_switch_cfg = kill_switch_cfg or KILL_SWITCH
    volume_cfg = volume_cfg or VOLUME
    if session_cfg is None:
        from config.settings import SESSION_FILTER
        session_cfg = SESSION_FILTER
    gate = RiskGate(risk_cfg, kill_switch_cfg=kill_switch_cfg, volume_cfg=volume_cfg, session_cfg=session_cfg)
    result = BacktestResult(starting_equity=starting_equity)

    needed = max(ichimoku_cfg.senkou_b_period, ichimoku_cfg.kijun_period, ichimoku_cfg.tenkan_period) + ichimoku_cfg.displacement

    equity = starting_equity
    open_trade: Trade | None = None
    consecutive_losses = 0
    last_loss_time: datetime | None = None
    recent_closed: list[Trade] = []  # for daily/weekly pnl% windows

    def pnl_pct_since(now: datetime, lookback: timedelta) -> float:
        cutoff = now - lookback
        pnl = sum(t.pnl for t in recent_closed if t.exit_time and t.exit_time >= cutoff)
        return (pnl / equity * 100.0) if equity else 0.0

    def reject(reason: str) -> None:
        result.rejections[reason] = result.rejections.get(reason, 0) + 1

    highs_all = [float(b["high"]) for b in bars]
    lows_all = [float(b["low"]) for b in bars]
    closes_all = [float(b["close"]) for b in bars]

    point = 0.01  # XAUUSD point size on this broker (spread field is in points)

    for i in range(needed, len(bars)):
        bar = bars[i]
        now = datetime.fromtimestamp(int(bar["time"]), tz=timezone.utc)
        result.bars_evaluated += 1

        snap = compute_ichimoku(
            highs_all[: i + 1], lows_all[: i + 1], closes_all[: i + 1],
            tenkan_period=ichimoku_cfg.tenkan_period, kijun_period=ichimoku_cfg.kijun_period,
            senkou_b_period=ichimoku_cfg.senkou_b_period, displacement=ichimoku_cfg.displacement,
        )

        # --- manage an already-open trade: trail the stop, then check this
        #     bar's range against the (possibly just-moved) SL/TP ---
        if open_trade is not None:
            open_trade.bars_held += 1
            if ichimoku_cfg.use_kijun_trailing_stop and snap is not None:
                direction_enum = Direction.LONG if open_trade.direction == "long" else Direction.SHORT
                new_sl = next_trailing_sl(direction_enum, open_trade.sl_price, snap.kijun)
                if new_sl is not None:
                    open_trade.sl_price = new_sl
            hit_sl = (bar["low"] <= open_trade.sl_price) if open_trade.direction == "long" else (bar["high"] >= open_trade.sl_price)
            hit_tp = (bar["high"] >= open_trade.tp_price) if open_trade.direction == "long" else (bar["low"] <= open_trade.tp_price)
            if hit_sl or hit_tp:
                # Conservative: if both are technically touched within this single
                # bar's range, assume the worse outcome (SL) happened first.
                exit_reason = "sl" if hit_sl else "tp"
                exit_price = open_trade.sl_price if hit_sl else open_trade.tp_price
                pip_move = (exit_price - open_trade.entry_price) / PIP_SIZE
                if open_trade.direction == "short":
                    pip_move = -pip_move
                pnl = pip_move * pip_value_per_lot(contract_size, PIP_SIZE) * open_trade.lots
                open_trade.exit_time = now
                open_trade.exit_price = exit_price
                open_trade.exit_reason = exit_reason
                open_trade.pnl = pnl
                equity += pnl
                recent_closed.append(open_trade)
                if pnl <= 0:
                    consecutive_losses += 1
                    last_loss_time = now
                else:
                    consecutive_losses = 0
                    last_loss_time = None
                result.equity_curve.append((now, equity))
                open_trade = None
            else:
                continue  # position still open — don't evaluate a new signal this bar

        # --- evaluate a new signal on this closed bar ---
        if snap is None:
            continue

        atr_window = bars[max(0, i + 1 - atr_lookback_bars): i + 1]
        atr_pips = (max(float(b["high"]) for b in atr_window) - min(float(b["low"]) for b in atr_window)) / PIP_SIZE

        higher_tf_snap = None
        if ichimoku_cfg.require_mtf_alignment:
            # Bounded window, not the full history from index 0 — resampling the
            # entire series at every single bar would be O(n^2) over a long
            # backtest. (needed + 5) higher-TF bars is comfortably more than
            # compute_ichimoku needs for its own longest lookback + displacement.
            window_start = max(0, i + 1 - (needed + 5) * ichimoku_cfg.mtf_resample_factor)
            resampled = resample_bars(bars[window_start: i + 1], ichimoku_cfg.mtf_resample_factor)
            if resampled:
                higher_tf_snap = compute_ichimoku(
                    [b["high"] for b in resampled], [b["low"] for b in resampled], [b["close"] for b in resampled],
                    tenkan_period=ichimoku_cfg.tenkan_period, kijun_period=ichimoku_cfg.kijun_period,
                    senkou_b_period=ichimoku_cfg.senkou_b_period, displacement=ichimoku_cfg.displacement,
                )

        intent = propose(snap, atr_pips, pip_size=PIP_SIZE, cfg=ichimoku_cfg, risk_cfg=risk_cfg,
                          higher_tf_snap=higher_tf_snap)
        if intent is None:
            continue

        spread_pips = float(bar["spread"]) * point / PIP_SIZE
        account = AccountState(
            equity=equity, balance=equity, open_positions=0,
            daily_pnl_pct=pnl_pct_since(now, timedelta(days=1)),
            weekly_pnl_pct=pnl_pct_since(now, timedelta(days=7)),
            consecutive_losses=consecutive_losses,
            time_since_last_loss=(now - last_loss_time) if last_loss_time else None,
        )
        decision = gate.evaluate(intent, spread_pips, account, now=now)
        if not decision.approved:
            reject(decision.reason)
            continue

        lots = resolve_lot_size(decision, intent, contract_size, PIP_SIZE,
                                 volume_min=volume_cfg.min_lot, volume_max=volume_cfg.max_lot, volume_step=0.01)
        if lots <= 0:
            reject("lot size rounded to 0")
            continue

        entry_price = float(bar["close"])
        if intent.direction == Direction.LONG:
            sl_price = entry_price - intent.sl_pips * PIP_SIZE
            tp_price = entry_price + intent.tp_pips * PIP_SIZE
        else:
            sl_price = entry_price + intent.sl_pips * PIP_SIZE
            tp_price = entry_price - intent.tp_pips * PIP_SIZE

        open_trade = Trade(
            direction=intent.direction.value, entry_time=now, entry_price=entry_price,
            sl_price=sl_price, tp_price=tp_price, lots=lots,
        )
        result.trades.append(open_trade)

    result.ending_equity = equity
    return result
