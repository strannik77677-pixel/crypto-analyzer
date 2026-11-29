"""H003: дневной тренд-фильтр (close > EMA) против buy&hold."""
import numpy as np
import pandas as pd

from .event_study import in_split


def daily(p: pd.DataFrame) -> pd.DataFrame:
    """Дневки UTC из часовых свечей. Только полные дни (24 свечи)."""
    d = p[["open", "high", "low", "close"]].resample("1D").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"})
    cnt = p["close"].resample("1D").count()
    return d[cnt >= 23].dropna()


def positions(d: pd.DataFrame, ema_n: int) -> pd.Series:
    """Позиция на день D решается по закрытию D-1 и исполняется по open[D]. До прогрева EMA — в рынке."""
    ema = d["close"].ewm(span=ema_n, adjust=False, min_periods=ema_n).mean()
    signal = (d["close"] > ema) | ema.isna()
    return signal.shift(1, fill_value=True).astype(float)


def metrics(eq: np.ndarray, r: np.ndarray) -> dict:
    years = len(r) / 365
    total = eq[-1] - 1
    cagr = eq[-1] ** (1 / years) - 1 if years > 0 and eq[-1] > 0 else np.nan
    dd = (eq / np.maximum.accumulate(eq) - 1).min()
    sharpe = r.mean() / r.std() * np.sqrt(365) if r.std() > 0 else np.nan
    return {"total": total, "cagr": cagr, "max_dd": dd, "calmar": cagr / abs(dd) if dd < 0 else np.nan,
            "sharpe": sharpe}


def backtest(d: pd.DataFrame, ema_n: int, split, cost_side: float) -> dict:
    pos_all = positions(d, ema_n)
    m = in_split(d.index, split)
    o = d["open"][m]
    r = (o.shift(-1) / o - 1).fillna(0).to_numpy()   # open[D] -> open[D+1]
    out = {}
    for name, w in {"buy_hold": np.ones(m.sum()), "trend": pos_all[m].to_numpy()}.items():
        sw = np.abs(np.diff(np.r_[1.0, w]))  # старт в рынке у обоих вариантов
        net = w * r - sw * cost_side
        eq = np.cumprod(1 + net)
        out[name] = {**metrics(eq, net), "time_in_market": w.mean(), "switches": int(sw.sum()), "_net": net}
    return out


def sharpe_diff_ci(a: np.ndarray, b: np.ndarray, n: int, seed: int, block: int = 30):
    """Блочный bootstrap по ~месяцам: Sharpe(a) − Sharpe(b)."""
    rng = np.random.default_rng(seed)
    nb = len(a) // block
    if nb < 3:
        return np.nan, np.nan
    A, B = a[:nb * block].reshape(nb, block), b[:nb * block].reshape(nb, block)
    sh = lambda x: x.mean() / x.std() * np.sqrt(365) if x.std() > 0 else 0.0
    diffs = []
    for _ in range(n):
        k = rng.integers(0, nb, nb)
        diffs.append(sh(A[k].ravel()) - sh(B[k].ravel()))
    return np.percentile(diffs, 2.5), np.percentile(diffs, 97.5)
