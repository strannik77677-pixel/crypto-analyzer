"""Технические индикаторы. Чистые функции над pandas: значение в строке t использует только строки <= t.

Сглаживание Уайлдера (RSI, ATR, ADX) = EMA с alpha = 1/n, как в оригинальных формулах и в TradingView/TA-Lib
(кроме стартового значения: у нас прогрев через min_periods, первые n-1 значений — NaN)."""
import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def _wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up, dn = _wilder(d.clip(lower=0), n), _wilder((-d).clip(lower=0), n)
    rs = up / dn
    out = 100 - 100 / (1 + rs)
    return out.where(dn != 0, 100.0).where(up.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def true_range(high, low, close) -> pd.Series:
    pc = close.shift(1)
    return pd.concat([high - low, (high - pc).abs(), (low - pc).abs()], axis=1).max(axis=1)


def atr(high, low, close, n: int = 14) -> pd.Series:
    return _wilder(true_range(high, low, close), n)


def adx(high, low, close, n: int = 14) -> pd.DataFrame:
    up, dn = high.diff(), -low.diff()
    plus_dm = up.where((up > dn) & (up > 0), 0.0)
    minus_dm = dn.where((dn > up) & (dn > 0), 0.0)
    tr = _wilder(true_range(high, low, close), n)
    plus_di = 100 * _wilder(plus_dm, n) / tr
    minus_di = 100 * _wilder(minus_dm, n) / tr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di)
    return pd.DataFrame({"adx": _wilder(dx, n), "plus_di": plus_di, "minus_di": minus_di})


def stochastic(high, low, close, k: int = 14, smooth_k: int = 3, d: int = 3) -> pd.DataFrame:
    """Медленный стохастик: %K = SMA(smooth_k) от быстрого %K, %D = SMA(d) от %K."""
    ll, hh = low.rolling(k, min_periods=k).min(), high.rolling(k, min_periods=k).max()
    fast = 100 * (close - ll) / (hh - ll)
    slow_k = sma(fast, smooth_k)
    return pd.DataFrame({"k": slow_k, "d": sma(slow_k, d)})


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    return (np.sign(close.diff()).fillna(0) * volume).cumsum()


def vwap(high, low, close, volume, anchor: str = "1D") -> pd.Series:
    """VWAP, сбрасывается в начале каждого периода anchor (по умолчанию сутки UTC). Индекс — DatetimeIndex."""
    tp = (high + low + close) / 3
    key = close.index.floor(anchor)
    pv = (tp * volume).groupby(key).cumsum()
    vv = volume.groupby(key).cumsum()
    return pv / vv


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    return pd.DataFrame({"mid": mid, "upper": mid + k * sd, "lower": mid - k * sd})


def resample_ohlcv(df: pd.DataFrame, rule: str, min_count: int) -> pd.DataFrame:
    """Свечи старшего таймфрейма из 1h. Индекс — время открытия. Неполные свечи отбрасываются."""
    agg = df[["open", "high", "low", "close", "volume"]].resample(rule).agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    cnt = df["close"].resample(rule).count()
    return agg[cnt >= min_count].dropna()


def align_closed(higher: pd.DataFrame, rule: str, base_index: pd.DatetimeIndex) -> pd.DataFrame:
    """Значения старшего ТФ на часовой сетке: в часовой строке t (закрытие t+1h) видна только
    старшая свеча, закрывшаяся не позже t+1h. Защита от заглядывания в будущее."""
    h = higher.copy()
    h.index = h.index + pd.Timedelta(rule)              # время закрытия старшей свечи
    known_at = base_index + pd.Timedelta(hours=1)       # время закрытия часовой свечи
    out = h.reindex(h.index.union(known_at)).ffill().reindex(known_at)
    out.index = base_index
    return out
