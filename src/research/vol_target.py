"""H005: портфель с весами по волатильности и целевой волатильностью, без плеча."""
import numpy as np
import pandas as pd

from .event_study import in_split
from .trend_filter import metrics

VOL_N, REBAL_D = 30, 7


def panel_daily(dailies: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    O = pd.DataFrame({s: d["open"] for s, d in dailies.items()}).dropna()
    C = pd.DataFrame({s: d["close"] for s, d in dailies.items()}).reindex(O.index)
    return O, C


def cov_known_at_open(C: pd.DataFrame) -> pd.Series:
    """Ковариация дневных доходностей close-to-close по вчерашнее закрытие включительно (для дня D известна на open[D])."""
    rc = C.pct_change()
    return rc.rolling(VOL_N).cov().groupby(level=0).apply(lambda x: x.values).shift(1)


def vt_weights(cov: np.ndarray, target_ann: float) -> np.ndarray:
    vol = np.sqrt(np.diag(cov))
    inv = 1 / vol
    w = inv / inv.sum()
    port = np.sqrt(w @ cov @ w) * np.sqrt(365)
    return w * min(1.0, target_ann / port)


def simulate(O: pd.DataFrame, weights_fn, split, cost_side: float) -> dict:
    m = in_split(O.index, split)
    idx = np.flatnonzero(m)
    o = O.to_numpy()
    value, h = 1.0, np.zeros(O.shape[1])
    eq, expo = [], []
    for k, t in enumerate(idx):
        if t + 1 >= len(o):
            break
        if k % REBAL_D == 0:
            w = weights_fn(t)
            if w is not None:
                new = w * value
                value -= np.abs(new - h).sum() * cost_side
                h = w * value
        cash = value - h.sum()
        h = h * (o[t + 1] / o[t])
        value = cash + h.sum()
        eq.append(value); expo.append(h.sum() / value)
    eq = np.array(eq)
    r = np.diff(np.r_[1.0, eq]) / np.r_[1.0, eq[:-1]]
    return {**metrics(eq, r), "avg_exposure": float(np.mean(expo)), "_eq": eq}
