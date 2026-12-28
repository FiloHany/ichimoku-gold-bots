from domain.ichimoku import compute_ichimoku


def test_returns_none_when_insufficient_history():
    # needs tenkan/kijun/senkou_b (max=8) + displacement(3) = 11 bars; give it 10
    highs = [float(i) for i in range(10)]
    lows = [float(i) for i in range(10)]
    closes = [float(i) for i in range(10)]
    snap = compute_ichimoku(highs, lows, closes, tenkan_period=3, kijun_period=5, senkou_b_period=8, displacement=3)
    assert snap is None


def test_hand_computed_values_small_periods():
    # 15 bars, index 0..14. high[i] = 100+i, low[i] = 90+i, close[i] = 95+i.
    n = 15
    highs = [100.0 + i for i in range(n)]
    lows = [90.0 + i for i in range(n)]
    closes = [95.0 + i for i in range(n)]

    snap = compute_ichimoku(highs, lows, closes, tenkan_period=3, kijun_period=5, senkou_b_period=8, displacement=3)
    assert snap is not None

    # Tenkan: last 3 bars are indices 12,13,14 -> highs 112..114, lows 102..104
    # midpoint = (114 + 102) / 2 = 108.0
    assert snap.tenkan == 108.0

    # Kijun: last 5 bars -> highs 110..114, lows 100..104 -> (114+100)/2 = 107.0
    assert snap.kijun == 107.0

    # Senkou A = (tenkan + kijun) / 2 = (108 + 107) / 2 = 107.5
    assert snap.senkou_a == 107.5

    # Senkou B: last 8 bars -> highs 107..114, lows 97..104 -> (114+97)/2 = 105.5
    assert snap.senkou_b == 105.5

    # price = close[-1] = 95 + 14 = 109
    assert snap.price == 109.0

    # chikou close_n_back = close[-1 - 3] = close[11] = 95 + 11 = 106
    assert snap.close_n_back == 106.0


def test_cloud_and_direction_properties():
    n = 15
    highs = [100.0 + i for i in range(n)]
    lows = [90.0 + i for i in range(n)]
    closes = [95.0 + i for i in range(n)]
    snap = compute_ichimoku(highs, lows, closes, tenkan_period=3, kijun_period=5, senkou_b_period=8, displacement=3)

    assert snap.cloud_top == max(snap.senkou_a, snap.senkou_b)
    assert snap.cloud_bottom == min(snap.senkou_a, snap.senkou_b)
    # An uptrending series: tenkan(108) > kijun(107) -> bullish TK
    assert snap.tk_bullish is True
    assert snap.tk_bearish is False
    # price(109) above cloud_top(107.5) -> above cloud
    assert snap.price_above_cloud is True
    assert snap.price_in_cloud is False
    # chikou: close(109) > close_n_back(106) -> bullish
    assert snap.chikou_bullish is True
