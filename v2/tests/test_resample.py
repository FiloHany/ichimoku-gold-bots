from domain.resample import resample_bars


def _bar(t, o, h, l, c):
    return {"time": t, "open": o, "high": h, "low": l, "close": c}


def test_aggregates_complete_chunks_only():
    # 9 bars, factor 4 -> 2 complete chunks of 4, 1 leftover bar dropped.
    bars = [_bar(i, 100 + i, 100 + i + 1, 100 + i - 1, 100 + i + 0.5) for i in range(9)]
    out = resample_bars(bars, factor=4)
    assert len(out) == 2


def test_aggregated_ohlc_is_correct():
    bars = [
        _bar(0, 100, 105, 95, 102),
        _bar(1, 102, 108, 101, 107),
        _bar(2, 107, 110, 103, 104),
        _bar(3, 104, 106, 99, 105),
    ]
    out = resample_bars(bars, factor=4)
    assert len(out) == 1
    chunk = out[0]
    assert chunk["open"] == 100       # first bar's open
    assert chunk["close"] == 105      # last bar's close
    assert chunk["high"] == 110       # max high across the chunk
    assert chunk["low"] == 95         # min low across the chunk
    assert chunk["time"] == 0         # first bar's time


def test_factor_one_passes_through_unchanged():
    bars = [_bar(i, 100, 101, 99, 100.5) for i in range(5)]
    out = resample_bars(bars, factor=1)
    assert len(out) == 5
    assert out[0]["close"] == 100.5


def test_empty_input_returns_empty():
    assert resample_bars([], factor=4) == []
