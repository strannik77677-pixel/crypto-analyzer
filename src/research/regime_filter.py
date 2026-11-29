"""H002: перегрев лонгов как фильтр. Условная доходность и buy&hold с выходом в кэш."""
import numpy as np
import pandas as pd

from .event_study import in_split


def hot_mask(p: pd.DataFrame, funding_min: float, oi7_min: float) -> pd.Series:
    return (p["funding_pctile"] >= funding_min) & (p["oi7_pctile"] >= oi7_min)


def fwd_open_returns(p: pd.DataFrame, h: int) -> pd.Series:
    """Строка t известна к закрытию t → вход open[t+1], выход open[t+1+h]."""
    o = p["open"]
    return o.shift(-(1 + h)) / o.shift(-1) - 1


def block_bootstrap_diff(ret: np.ndarray, hot: np.ndarray, block: np.ndarray, n: int, rng) -> np.ndarray:
    """Разница средних (hot − normal) при ресэмплинге целых блоков (недель): учитывает перекрытие окон."""
    ub = np.unique(block)
    sums_h = np.array([ret[(block == b) & hot].sum() for b in ub])
    cnt_h = np.array([((block == b) & hot).sum() for b in ub])
    sums_n = np.array([ret[(block == b) & ~hot].sum() for b in ub])
    cnt_n = np.array([((block == b) & ~hot).sum() for b in ub])
    out = np.empty(n)
    for i in range(n):
        k = rng.integers(0, len(ub), len(ub))
        ch, cn = cnt_h[k].sum(), cnt_n[k].sum()
        out[i] = (sums_h[k].sum() / ch if ch else np.nan) - (sums_n[k].sum() / cn if cn else np.nan)
    return out


def conditional_study(p, hot, splits, h, n_boot, seed, include_test=False) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    r = fwd_open_returns(p, h)
    rows = []
    for name, split in splits.items():
        if name == "test" and not include_test:
            continue
        m = in_split(p.index, split) & r.notna().to_numpy() & p["funding_pctile"].notna().to_numpy() \
            & p["oi7_pctile"].notna().to_numpy()
        rr, hh = r.to_numpy()[m], hot.to_numpy()[m]
        block = (np.arange(len(p))[m] // 168)
        row = {"split": name, "hours": int(m.sum()), "hot_share": hh.mean() if len(hh) else np.nan,
               "hot_episodes": int((np.diff(np.r_[0, hh.astype(int)]) == 1).sum()),
               "mean_hot": rr[hh].mean() if hh.any() else np.nan,
               "mean_normal": rr[~hh].mean() if (~hh).any() else np.nan}
        row["diff"] = row["mean_hot"] - row["mean_normal"]
        if hh.any() and (~hh).any():
            b = block_bootstrap_diff(rr, hh, block, n_boot, rng)
            row["ci_low"], row["ci_high"] = np.nanpercentile(b, 2.5), np.nanpercentile(b, 97.5)
        rows.append(row)
    return pd.DataFrame(rows)


def filtered_buy_hold(p, hot, split, cost_side: float) -> dict:
    """Позиция 1, кроме перегрева (решение по закрытию t, действует с open[t+1]). Издержки на каждое переключение."""
    m = in_split(p.index, split)
    o = p["open"][m]
    r = (o.shift(-1) / o - 1).fillna(0).to_numpy()          # open[t] → open[t+1]
    pos = (~hot[m].fillna(False)).shift(1, fill_value=True).astype(float).to_numpy()  # решение с прошлого часа
    res = {}
    for name, w in {"buy_hold": np.ones_like(pos), "filtered": pos}.items():
        sw = np.abs(np.diff(np.r_[1.0, w]))
        eq = np.cumprod(1 + w * r - sw * cost_side)
        dd = (eq / np.maximum.accumulate(eq) - 1).min()
        res[name] = {"total": eq[-1] - 1, "max_dd": dd, "time_in_market": w.mean(), "switches": int(sw.sum())}
    return res
