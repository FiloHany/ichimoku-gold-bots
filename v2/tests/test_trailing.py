from domain.trailing import next_trailing_sl
from domain.trade_intent import Direction


def test_long_trails_up_when_kijun_above_current_sl():
    assert next_trailing_sl(Direction.LONG, current_sl=100.0, kijun=102.0) == 102.0


def test_long_never_loosens_when_kijun_below_current_sl():
    assert next_trailing_sl(Direction.LONG, current_sl=100.0, kijun=95.0) is None


def test_short_trails_down_when_kijun_below_current_sl():
    assert next_trailing_sl(Direction.SHORT, current_sl=100.0, kijun=97.0) == 97.0


def test_short_never_loosens_when_kijun_above_current_sl():
    assert next_trailing_sl(Direction.SHORT, current_sl=100.0, kijun=105.0) is None


def test_exactly_equal_kijun_does_not_trigger_a_change():
    assert next_trailing_sl(Direction.LONG, current_sl=100.0, kijun=100.0) is None
    assert next_trailing_sl(Direction.SHORT, current_sl=100.0, kijun=100.0) is None
