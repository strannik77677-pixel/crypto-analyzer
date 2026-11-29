"""Контроль качества. Ничего не чинит молча: дыры остаются NaN, проблемы попадают в отчёт."""
import pandas as pd


def check(df: pd.DataFrame, freq: str, name: str, value_cols: list[str],
          max_gap_share: float = 0.01, jump_limit: float | None = None,
          positive: bool = True) -> dict:
    t = df["event_time"].dt.floor("s")  # funding Binance приходит с +2 мс
    expected = pd.date_range(t.min(), t.max(), freq=freq)
    missing = expected.difference(pd.DatetimeIndex(t))
    rep = {
        "name": name,
        "rows": len(df),
        "from": str(t.min()), "to": str(t.max()),
        "duplicates": int(t.duplicated().sum()),
        "missing": len(missing),
        "missing_share": round(len(missing) / max(len(expected), 1), 5),
        "nan_values": int(df[value_cols].isna().sum().sum()),
        "non_positive": int((df[value_cols] <= 0).sum().sum()) if positive else 0,
    }
    if jump_limit is not None and "close" in df:
        rep["extreme_jumps"] = int((df["close"].pct_change().abs() > jump_limit).sum())
    rep["ok"] = (rep["duplicates"] == 0 and rep["missing_share"] <= max_gap_share
                 and rep["nan_values"] == 0 and rep["non_positive"] == 0)
    return rep
