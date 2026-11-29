"""«Три экрана» Элдера на 1h-свечах с экранами 1d и 4h. Правила зафиксированы в HYPOTHESES.md (H008).

Время: строка t — часовая свеча [t, t+1h). Всё, что используется для решения в часе t, известно к закрытию t−1:
старшие таймфреймы берутся только по закрытым свечам (indicators.align_closed)."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from src import indicators as I


@dataclass(frozen=True)
class Params:
    ema_n: int = 13
    stoch_k: int = 14
    stoch_smooth: int = 3
    stoch_max: float = 30.0
    atr_n: int = 14
    stop_atr: float = 2.0
    risk: float = 0.005
    cost_side: float = 0.0015


def prepare(h1: pd.DataFrame, p: Params = Params()) -> pd.DataFrame:
    """h1: часовые свечи с DatetimeIndex (время открытия). Возвращает h1 + колонки экранов."""
    h1 = h1[["open", "high", "low", "close", "volume"]].copy()
    d1 = I.resample_ohlcv(h1, "1D", 23)
    e = I.ema(d1["close"], p.ema_n)
    hist = I.macd(d1["close"])["hist"]
    daily = pd.DataFrame({
        "trend_up": (e > e.shift(1)) & (hist > hist.shift(1)),
        "exit_flag": ~(hist > hist.shift(1)) & hist.notna() & hist.shift(1).notna(),
    }).astype(float)
    h4 = I.resample_ohlcv(h1, "4h", 4)
    four = pd.DataFrame({
        "stoch_k": I.stochastic(h4["high"], h4["low"], h4["close"], p.stoch_k, p.stoch_smooth)["k"],
        "atr4": I.atr(h4["high"], h4["low"], h4["close"], p.atr_n),
    })
    out = h1.join(I.align_closed(daily, "1D", h1.index)).join(I.align_closed(four, "4h", h1.index))
    out["setup"] = (out["trend_up"] == 1) & (out["stoch_k"] < p.stoch_max) & out["atr4"].notna()
    return out


def simulate(x: pd.DataFrame, symbol: str, p: Params = Params()) -> list[dict]:
    o, h, l = x["open"].to_numpy(), x["high"].to_numpy(), x["low"].to_numpy()
    setup, ex, atr4 = x["setup"].to_numpy(), x["exit_flag"].to_numpy(), x["atr4"].to_numpy()
    idx = x.index
    trades, pos = [], None
    c = p.cost_side

    def close(i, price, reason):
        e, s = pos["entry"], pos["stop"]
        pnl = price - e - c * (e + price)
        trades.append({"symbol": symbol, "entry_time": idx[pos["i"]], "exit_time": idx[i], "entry": e, "stop": s,
                       "exit": price, "risk_dist": e - s, "R": pnl / (e - s), "ret": pnl / e,
                       "reason": reason, "hours": i - pos["i"] + 1})

    for i in range(1, len(x)):
        if np.isnan(o[i]) or np.isnan(h[i - 1]):
            continue
        if pos is None:
            if setup[i - 1] and h[i] > h[i - 1]:
                entry = max(o[i], h[i - 1])
                stop = entry - p.stop_atr * atr4[i - 1]
                if stop <= 0 or not np.isfinite(stop):
                    continue
                pos = {"i": i, "entry": entry, "stop": stop}
                if l[i] <= stop:                       # консервативно: стоп в том же часе
                    close(i, stop, "stop"); pos = None
            continue
        if ex[i - 1] == 1:                             # дневной MACD перестал расти — выходим на открытии
            close(i, o[i], "macd_exit"); pos = None
        elif o[i] <= pos["stop"]:                      # гэп под стоп
            close(i, o[i], "stop_gap"); pos = None
        elif l[i] <= pos["stop"]:
            close(i, pos["stop"], "stop"); pos = None
    return trades


def equity_curve(trades: pd.DataFrame, p: Params = Params()) -> pd.DataFrame:
    """Капитал при риске 0.5% на сделку, без плеча: доля капитала в позиции не больше 100%.
    Сделки применяются в порядке выхода (упрощение: одновременные позиции не ограничиваются по сумме)."""
    t = trades.sort_values("exit_time").copy()
    frac = np.minimum(p.risk * t["entry"] / t["risk_dist"], 1.0)   # доля капитала в сделке
    t["eq_ret"] = frac * t["ret"]
    t["equity"] = np.cumprod(1 + t["eq_ret"].to_numpy())
    return t
