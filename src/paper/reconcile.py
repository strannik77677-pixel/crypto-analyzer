"""Бэктест кандидата B с той же даты старта и тем же ребалансом, что у paper trading."""
import numpy as np
import pandas as pd

from src.data import storage
from src.research.trend_filter import daily, positions
from src.research.vol_target import panel_daily
from . import trader


def load_dailies() -> dict[str, pd.DataFrame]:
    return {s: daily(storage.load("klines_1h", s).set_index("event_time")) for s in trader.SYMBOLS}


def backtest_b(dailies: dict, start: pd.Timestamp, with_trend: bool = True) -> pd.Series:
    """Стоимость портфеля на открытии каждого дня (после ребаланса). with_trend=False — равные веса всегда."""
    O, _ = panel_daily(dailies)
    T = pd.DataFrame({s: positions(dailies[s][["open", "close"]].reindex(O.index), trader.EMA_N)
                      for s in trader.SYMBOLS})
    O, T = O[O.index >= start], T[T.index >= start]
    if not with_trend:
        T[:] = 1.0
    n = len(trader.SYMBOLS)
    o, t = O.to_numpy(), T.to_numpy()
    value, h, out = trader.START_CAPITAL, np.zeros(n), []
    for k in range(len(o)):
        if k % trader.REBAL_D == 0:
            new = t[k] / n * value
            value -= np.abs(new - h).sum() * trader.COST_SIDE
            h = new
        out.append(value)
        if k + 1 < len(o):
            cash = value - h.sum()
            h = h * o[k + 1] / o[k]
            value = cash + h.sum()
    return pd.Series(out, index=O.index.tz_localize(None).normalize(), name="backtest")


def compare(equity: pd.DataFrame, dailies: dict) -> pd.DataFrame:
    start = pd.Timestamp(equity.date.iat[0], tz="UTC")
    bt = backtest_b(dailies, start).reset_index().rename(columns={"index": "date", "event_time": "date"})
    bt.columns = ["date", "backtest"]
    m = equity.merge(bt, on="date", how="inner")
    m["diff_pct"] = (m["value"] / m["backtest"] - 1) * 100
    return m
