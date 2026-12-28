# Ichimoku v3 — v1's strategy on M5

A copy of `ichimoku_trading_system/` (v1) that makes every decision on closed
**5-minute** bars instead of 1-minute bars. The strategy itself is unchanged:
Tenkan 9 / Kijun 26 / Senkou B 52 / displacement 26, triple confirmation
(Tenkan vs Kijun + price vs cloud + Chikou), SL at the Kijun distance clamped to
0.8–4x the 14-bar range, TP at 2R, and v1's kill switch, loss caps and 0.01-lot sizing.

On M5 the same periods cover 5x more time (Kijun = 2h10, Senkou B = 4h20,
range window = 70 min), so stops and targets are wider and trades last longer.

| | v1 | v3 |
|---|---|---|
| Timeframe | M1 | **M5** |
| Magic number | 772001 | **772004** |
| Positions counted | every position on the symbol | **only magic 772004** |
| Live with no credentials in `.env` | attaches to whatever terminal is open | **refuses to start** |
| Backtest costs | none | **spread + gap fills + broker swap** (`--v1-fills` turns them off) |

Running v3's engine with `--v1-fills` over the same M5 bars as v1's engine
gives identical trades (763/763), so the strategy really is v1's.

## Run

```
copy .env.example .env        # give v3 its own terminal + account first
python main.py --dry-run      # logs a decision per closed M5 bar, sends nothing
python main.py                # live
python -m pytest -q           # 39 tests
python scripts/run_backtest.py                       # M5, all history (~524 days)
python scripts/run_backtest.py --timeframe M1 --days 105   # v1's timeframe, same engine
```

Backtests and the dry run attach to the terminal read-only (no login), so set
`MT5_PATH` alone to borrow another terminal's price history safely.

## Backtest (XAUUSD, MetaQuotes-Demo, 0.01 lots, $10,000, all costs)

| Run | Trades | Win % | PF | Net P&L | Max DD |
|---|---|---|---|---|---|
| M5, 2025-05-29 → 2026-11-04 (524 days) | 761 | 33.9 | 1.07 | **+$958 (+9.6%)** | 7.9% |
| M5, last 105 days | 123 | 31.7 | 1.06 | +$132 | 5.9% |
| M1 (v1's timeframe), same 105 days | 514 | 32.3 | 0.93 | −$268 | 6.0% |

v1's parameters were not tuned on this data, so the 524-day run is not
curve-fit. But the edge is thin and fragile:

- The 10 best trades made $1,969; without them the other 751 lose $1,011.
- 69 trades held over a weekend made $1,300; the other 692 lost $342.
- Almost all profit is on the long side (+$919 vs +$39) while gold rose
  ~$787/oz — holding 1 oz over the same span made about as much.
- The last two quarters are negative (2026-Q3 −$72, 2026-Q4 −$309).

Treat it as "better than M1", not as proven: forward-test with `--dry-run`
before trading it.
