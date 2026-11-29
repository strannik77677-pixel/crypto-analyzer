"""Event study: доходность после событий против случайных моментов того же периода. Всё после издержек."""
import numpy as np
import pandas as pd


def forward_returns(p: pd.DataFrame, entry_i: np.ndarray, h: int, cost: float) -> np.ndarray:
    opn = p["open"].to_numpy()
    exit_i = entry_i + h
    ok = exit_i < len(opn)
    r = np.full(len(entry_i), np.nan)
    r[ok] = opn[exit_i[ok]] / opn[entry_i[ok]] - 1 - cost
    return r


def in_split(times: pd.Series | pd.DatetimeIndex, split) -> np.ndarray:
    a, b = pd.Timestamp(split[0], tz="UTC"), pd.Timestamp(split[1], tz="UTC")
    t = pd.DatetimeIndex(times)
    return np.asarray((t >= a) & (t < b))


def summarize(ev_ret: np.ndarray, base_ret: np.ndarray, n_boot: int, n_perm: int, rng) -> dict:
    ev = ev_ret[~np.isnan(ev_ret)]
    base = base_ret[~np.isnan(base_ret)]
    res = {"n": len(ev), "mean": np.nan, "median": np.nan, "win_rate": np.nan,
           "ci_low": np.nan, "ci_high": np.nan, "base_mean": base.mean() if len(base) else np.nan,
           "excess": np.nan, "p_value": np.nan}
    if len(ev) == 0 or len(base) == 0:
        return res
    boots = rng.choice(ev, size=(n_boot, len(ev)), replace=True).mean(axis=1)
    perm = rng.choice(base, size=(n_perm, len(ev)), replace=True).mean(axis=1)
    res.update(mean=ev.mean(), median=np.median(ev), win_rate=(ev > 0).mean(),
               ci_low=np.percentile(boots, 2.5), ci_high=np.percentile(boots, 97.5),
               excess=ev.mean() - base.mean(), p_value=(perm >= ev.mean()).mean())
    return res


def study(p: pd.DataFrame, events: pd.DataFrame, splits: dict, horizons: list[int], cost: float,
          n_boot: int, n_perm: int, seed: int, include_test: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    ev = events[events.get("confirmed", False) == True].dropna(subset=["entry_i"]) if len(events) else events
    all_i = np.arange(len(p) - 1)
    for name, split in splits.items():
        if name == "test" and not include_test:
            continue
        ev_s = ev[in_split(ev["entry_time"], split)] if len(ev) else ev
        base_i = all_i[in_split(p.index[all_i], split)]
        for h in horizons:
            er = forward_returns(p, ev_s["entry_i"].to_numpy(int), h, cost) if len(ev_s) else np.array([])
            br = forward_returns(p, base_i, h, cost)
            rows.append({"split": name, "horizon_h": h, **summarize(er, br, n_boot, n_perm, rng)})
    return pd.DataFrame(rows)
