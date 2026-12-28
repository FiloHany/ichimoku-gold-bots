# Ichimoku trading bots

Three versions of an Ichimoku trend-following bot for MetaTrader 5.

| Folder | What it is |
| --- | --- |
| `v1` | XAUUSD on M1: Tenkan/Kijun, cloud and Chikou confirmation, risk gate and kill switch |
| `v2` | v1 plus session, cloud-thickness and higher-timeframe filters, with a Kijun trailing stop |
| `v3` | v1's rules on M5, with spread, gap and swap costs in the backtest |

Each bot folder runs on its own: install its `requirements.txt`, set the MT5 values in `.env`, then run `python main.py --dry-run`.

## Results

v3's backtest made +9.6% over 524 days with a profit factor of 1.07, but its own README calls the edge thin: without the 10 best trades the result is a loss. On M1 the same rules lost money after costs.

This is research code, not financial advice.
