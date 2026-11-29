"""Индикаторы сверяются с независимой библиотекой `ta` (после прогрева, где разные стартовые значения уже сошлись)
и проверяются на отсутствие заглядывания в будущее."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import pandas as pd
import pytest
from src import indicators as I

ta = pytest.importorskip("ta")
WARM = 300


@pytest.fixture(scope="module")
def ohlcv():
    rng = np.random.default_rng(7)
    n = 2000
    t = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    opn = np.r_[close[0], close[:-1]]
    high = np.maximum(opn, close) * (1 + rng.uniform(0, 0.01, n))
    low = np.minimum(opn, close) * (1 - rng.uniform(0, 0.01, n))
    vol = rng.uniform(10, 100, n)
    return pd.DataFrame({"open": opn, "high": high, "low": low, "close": close, "volume": vol}, index=t)


def close_enough(a, b, tol=1e-6):
    a, b = pd.Series(a).iloc[WARM:], pd.Series(b).iloc[WARM:]
    assert np.allclose(a.to_numpy(), b.to_numpy(), rtol=tol, atol=tol), (a - b).abs().max()


def test_ema(ohlcv):
    close_enough(I.ema(ohlcv.close, 13), ta.trend.EMAIndicator(ohlcv.close, 13).ema_indicator())


def test_rsi(ohlcv):
    close_enough(I.rsi(ohlcv.close, 14), ta.momentum.RSIIndicator(ohlcv.close, 14).rsi())


def test_macd(ohlcv):
    m, r = I.macd(ohlcv.close), ta.trend.MACD(ohlcv.close)
    close_enough(m["macd"], r.macd()); close_enough(m["signal"], r.macd_signal()); close_enough(m["hist"], r.macd_diff())


def test_atr(ohlcv):
    close_enough(I.atr(ohlcv.high, ohlcv.low, ohlcv.close, 14),
                 ta.volatility.AverageTrueRange(ohlcv.high, ohlcv.low, ohlcv.close, 14).average_true_range(), tol=1e-4)


def test_adx(ohlcv):
    a = I.adx(ohlcv.high, ohlcv.low, ohlcv.close, 14)
    r = ta.trend.ADXIndicator(ohlcv.high, ohlcv.low, ohlcv.close, 14)
    close_enough(a["plus_di"], r.adx_pos(), tol=1e-3); close_enough(a["minus_di"], r.adx_neg(), tol=1e-3)
    close_enough(a["adx"], r.adx(), tol=1e-2)


def test_stochastic(ohlcv):
    s = I.stochastic(ohlcv.high, ohlcv.low, ohlcv.close, 14, 3, 3)
    r = ta.momentum.StochasticOscillator(ohlcv.high, ohlcv.low, ohlcv.close, 14, 3)
    close_enough(s["k"], r.stoch_signal())  # медленный %K = SMA3 быстрого
    assert s["k"].dropna().between(0, 100).all()


def test_obv(ohlcv):
    a = I.obv(ohlcv.close, ohlcv.volume)
    r = ta.volume.OnBalanceVolumeIndicator(ohlcv.close, ohlcv.volume).on_balance_volume()
    close_enough(a.diff(), r.diff())  # стартовая константа у библиотек разная, приращения одинаковые


def test_vwap_resets_daily(ohlcv):
    v = I.vwap(ohlcv.high, ohlcv.low, ohlcv.close, ohlcv.volume)
    first = v[v.index.hour == 0]
    tp = ((ohlcv.high + ohlcv.low + ohlcv.close) / 3)[first.index]
    assert np.allclose(first, tp)  # в первый час суток VWAP = типичной цене


def test_bollinger(ohlcv):
    b, r = I.bollinger(ohlcv.close), ta.volatility.BollingerBands(ohlcv.close, 20, 2)
    close_enough(b["upper"], r.bollinger_hband()); close_enough(b["lower"], r.bollinger_lband())


def test_indicators_have_no_lookahead(ohlcv):
    cut = 1500
    full, part = ohlcv, ohlcv.iloc[:cut]
    for f in [lambda d: I.rsi(d.close), lambda d: I.macd(d.close)["hist"], lambda d: I.atr(d.high, d.low, d.close),
              lambda d: I.adx(d.high, d.low, d.close)["adx"], lambda d: I.stochastic(d.high, d.low, d.close)["k"],
              lambda d: I.vwap(d.high, d.low, d.close, d.volume)]:
        pd.testing.assert_series_equal(f(full).iloc[:cut], f(part), check_names=False)


def test_align_closed_sees_only_finished_bars(ohlcv):
    d4 = I.resample_ohlcv(ohlcv, "4h", 4)
    al = I.align_closed(d4[["close"]], "4h", ohlcv.index)
    # часовая свеча 02:00 (закрытие 03:00): 4h-свеча 00:00 закрывается в 04:00 -> ещё не видна
    t = ohlcv.index[0] + pd.Timedelta(hours=2)
    assert np.isnan(al.loc[t, "close"])
    # часовая свеча 03:00 закрывается в 04:00 -> 4h-свеча 00:00 видна, её close = close часа 03:00
    t3 = ohlcv.index[0] + pd.Timedelta(hours=3)
    assert al.loc[t3, "close"] == ohlcv.close.iloc[3]
