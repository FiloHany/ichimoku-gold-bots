"""
Ichimoku Kinko Hyo — pure calculation over closed OHLC bars. No I/O, no MT5,
fully unit-testable against hand-computed values.

All five lines from simple (high+low)/2 midpoints over three lookbacks:
  Tenkan-sen   = midpoint(tenkan_period)
  Kijun-sen    = midpoint(kijun_period)
  Senkou A     = (Tenkan + Kijun) / 2, projected `displacement` bars FORWARD
  Senkou B     = midpoint(senkou_b_period), projected `displacement` bars FORWARD
  Chikou       = close, projected `displacement` bars BACKWARD

This module only computes the CURRENT snapshot (as of the latest closed bar) —
the cloud's forward projection is represented as "where the cloud will sit by
the time price gets there", and the Chikou check compares today's close against
price from `displacement` bars ago, rather than literally shifting arrays, since
that is the only comparison the strategy logic actually needs.
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class IchimokuSnapshot:
    tenkan: float
    kijun: float
    senkou_a: float  # cloud edge, as it will sit `displacement` bars from now
    senkou_b: float  # cloud edge, as it will sit `displacement` bars from now
    chikou_close: float        # today's close (what gets projected back)
    close_n_back: float        # close from `displacement` bars ago, for Chikou comparison
    price: float                # latest closed bar's close

    @property
    def cloud_top(self) -> float:
        return max(self.senkou_a, self.senkou_b)

    @property
    def cloud_bottom(self) -> float:
        return min(self.senkou_a, self.senkou_b)

    @property
    def cloud_bullish(self) -> bool:
        """Senkou A above Senkou B — the forward cloud itself leans bullish."""
        return self.senkou_a > self.senkou_b

    @property
    def price_above_cloud(self) -> bool:
        return self.price > self.cloud_top

    @property
    def price_below_cloud(self) -> bool:
        return self.price < self.cloud_bottom

    @property
    def price_in_cloud(self) -> bool:
        return self.cloud_bottom <= self.price <= self.cloud_top

    @property
    def tk_bullish(self) -> bool:
        return self.tenkan > self.kijun

    @property
    def tk_bearish(self) -> bool:
        return self.tenkan < self.kijun

    @property
    def chikou_bullish(self) -> bool:
        """Current close above price from `displacement` bars ago — confirms momentum."""
        return self.chikou_close > self.close_n_back

    @property
    def chikou_bearish(self) -> bool:
        return self.chikou_close < self.close_n_back


def _midpoint(highs: list[float], lows: list[float], period: int) -> float:
    window_h = highs[-period:]
    window_l = lows[-period:]
    return (max(window_h) + min(window_l)) / 2.0


def compute_ichimoku(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    tenkan_period: int = 9,
    kijun_period: int = 26,
    senkou_b_period: int = 52,
    displacement: int = 26,
) -> IchimokuSnapshot | None:
    """
    highs/lows/closes must be chronological (oldest first), CLOSED bars only —
    never include the currently-forming bar, or every line is computed on an
    incomplete candle and will repaint as the bar finishes.

    Returns None if there isn't enough history yet for the longest lookback
    (senkou_b_period) plus the displacement needed for the Chikou comparison —
    returning a partial/wrong snapshot would be worse than refusing to signal.
    """
    needed = max(senkou_b_period, kijun_period, tenkan_period) + displacement
    if len(highs) < needed or len(lows) < needed or len(closes) < needed:
        return None

    tenkan = _midpoint(highs, lows, tenkan_period)
    kijun = _midpoint(highs, lows, kijun_period)
    senkou_a = (tenkan + kijun) / 2.0
    senkou_b = _midpoint(highs, lows, senkou_b_period)

    price = closes[-1]
    chikou_close = closes[-1]
    close_n_back = closes[-1 - displacement]

    return IchimokuSnapshot(
        tenkan=tenkan, kijun=kijun, senkou_a=senkou_a, senkou_b=senkou_b,
        chikou_close=chikou_close, close_n_back=close_n_back, price=price,
    )
