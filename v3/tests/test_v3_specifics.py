"""What v3 changes relative to v1: the M5 timeframe, its own magic number, the
shared ATR helper, magic-filtered position counting, the trailing-window
speed-up in the backtest, and the live-mode credential guard."""
import random
from types import SimpleNamespace

import pytest

from config.settings import EXECUTION, ICHIMOKU, PIP_SIZE
from domain.atr import range_atr_pips
from domain.ichimoku import compute_ichimoku

OTHER_SYSTEMS_MAGIC = {772001, 772002, 772003, 773001, 773002, 990001}  # v1, v2, another bot, order-flow x2, news


def test_runs_on_m5_with_its_own_magic_number():
    assert EXECUTION.timeframe == "M5"
    assert EXECUTION.magic_number == 772004
    assert EXECUTION.magic_number not in OTHER_SYSTEMS_MAGIC


def test_strategy_numbers_are_v1s():
    assert (ICHIMOKU.tenkan_period, ICHIMOKU.kijun_period, ICHIMOKU.senkou_b_period, ICHIMOKU.displacement) == (9, 26, 52, 26)
    assert ICHIMOKU.require_cloud_confirmation and ICHIMOKU.require_chikou_confirmation
    assert EXECUTION.atr_lookback_bars == 14 and PIP_SIZE == 0.10


def test_range_atr_is_high_low_range_of_the_window():
    bars = [{"high": 100 + i, "low": 98 + i} for i in range(20)]
    # last 5 bars: highs 115..119, lows 113..117 -> range 119 - 113 = 6.0 = 60 pips
    assert range_atr_pips(bars, 5, 0.10) == pytest.approx(60.0)
    assert range_atr_pips(bars[:3], 5, 0.10) is None


def test_trailing_window_gives_identical_ichimoku():
    # The backtest passes only the last senkou_b + displacement bars; that must
    # never change a single value versus passing the whole history.
    rng = random.Random(7)
    price, highs, lows, closes = 2000.0, [], [], []
    for _ in range(400):
        price += rng.uniform(-3, 3)
        highs.append(price + rng.uniform(0, 2))
        lows.append(price - rng.uniform(0, 2))
        closes.append(price)
    needed = ICHIMOKU.senkou_b_period + ICHIMOKU.displacement
    for i in range(needed, 400):
        full = compute_ichimoku(highs[: i + 1], lows[: i + 1], closes[: i + 1])
        lo = i + 1 - needed
        window = compute_ichimoku(highs[lo: i + 1], lows[lo: i + 1], closes[lo: i + 1])
        assert full == window


def test_only_own_magic_positions_count(monkeypatch):
    import execution.mt5_client_impl as impl

    positions = (SimpleNamespace(magic=772001), SimpleNamespace(magic=772004), SimpleNamespace(magic=773002))
    monkeypatch.setattr(impl.mt5, "positions_get", lambda symbol=None: positions)
    monkeypatch.setattr(impl.mt5, "account_info", lambda: SimpleNamespace(
        equity=1000.0, balance=1000.0, login=1, server="demo", currency="USD"))
    client = impl.MT5Client(symbol="XAUUSD", magic_number=772004)
    assert client.get_account_info().open_positions == 1


def test_live_mode_refuses_without_credentials(monkeypatch):
    import data.price_sources as ps

    for key in ("MT5_PATH", "MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(ps.mt5, "initialize", lambda **kw: pytest.fail("must not touch the terminal"))
    with pytest.raises(RuntimeError, match="Live mode needs"):
        ps.connect_mt5(live=True)


def test_live_mode_refuses_a_terminal_logged_into_another_account(monkeypatch):
    import data.price_sources as ps

    monkeypatch.setenv("MT5_PATH", "C:/MT5_Master/terminal64.exe")
    monkeypatch.setenv("MT5_LOGIN", "222")
    monkeypatch.setenv("MT5_PASSWORD", "x")
    monkeypatch.setenv("MT5_SERVER", "demo")
    calls = []

    def fake_initialize(**kw):
        calls.append(kw)
        return True

    monkeypatch.setattr(ps.mt5, "initialize", fake_initialize)
    monkeypatch.setattr(ps.mt5, "account_info", lambda: SimpleNamespace(login=111))
    monkeypatch.setattr(ps.mt5, "shutdown", lambda: None)
    with pytest.raises(RuntimeError, match="logged into account 111"):
        ps.connect_mt5(live=True)
    assert all("login" not in kw for kw in calls)  # never attempted the account switch
