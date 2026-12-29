<img src=".github/banner.svg" width="100%" alt="Ichimoku Gold Bots: One strategy, three versions, and what changed when costs were counted.">

# Ichimoku Gold Bots

Trend-following bots for gold (XAUUSD) on MetaTrader 5. All three trade the same Ichimoku idea. Older versions are kept so the changes can be compared.

| Version | Timeframe | What changed |
| :-- | :-- | :-- |
| [`v1`](v1) | M1 | Base rules: Tenkan/Kijun, cloud and Chikou must agree |
| [`v2`](v2) | M15 backtest | Session, cloud-thickness and higher-timeframe filters, trailing stop |
| [`v3`](v3) | M5 | v1's rules, with spread, gap and swap costs in the backtest |

## Results

v3 is the only version whose backtest charges full costs, so it is the one to read. 0.01 lots on $10,000:

| Run | Trades | Win rate | Profit factor | Net | Max drawdown |
| :-- | --: | --: | --: | --: | --: |
| M5, 524 days | 761 | 33.9% | 1.07 | +9.6% | 7.9% |
| M1, 105 days | 514 | 32.3% | 0.93 | −$268 | 6.0% |

**The edge is thin.** Without the 10 best trades, the M5 run loses $1,011, and its last two quarters are negative. Details are in the [v3 README](v3/README.md).

## How it works

```mermaid
flowchart LR
  A[MT5 bars] --> B[Ichimoku signal]
  B --> C{{Risk gate}}
  C -->|blocked| J[(SQLite journal)]
  C -->|approved| D[Sizing] --> E[MT5 order]
  E --> J
```

- **Risk gate:** loss caps and a kill switch after a losing streak.
- **Journal:** approved and rejected decisions are both stored.
- **Same rules everywhere:** the backtest and the live loop share the strategy code.

## Quick start

Needs Windows with a MetaTrader 5 terminal. Each folder runs on its own.

```bash
cd v3
pip install -r requirements.txt
copy .env.example .env        # MT5 login, password, server
python main.py --dry-run      # logs decisions, sends no orders
python -m pytest -q
```

`v1` and `v2` read the same `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER` and `MT5_PATH` variables.

## Disclaimer

Research and educational code, not financial advice. Trading can lose money. Use a demo account.

---

Built by [Filopater Hany](https://github.com/FiloHany) · [LinkedIn](https://linkedin.com/in/filo-hany)
