"""Хранение сырых данных в Parquet. У каждой строки два времени:
event_time (когда событие произошло на бирже) и fetched_at (когда мы его получили)."""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2] / "data" / "raw"


def path(dataset: str, symbol: str) -> Path:
    return ROOT / dataset / f"{symbol}.parquet"


def load(dataset: str, symbol: str) -> pd.DataFrame | None:
    p = path(dataset, symbol)
    return pd.read_parquet(p) if p.exists() else None


def append(dataset: str, symbol: str, new: pd.DataFrame) -> pd.DataFrame:
    """Дописать новые строки, убрать дубли по event_time, сохранить."""
    old = load(dataset, symbol)
    df = new if old is None else pd.concat([old, new])
    df = df.drop_duplicates("event_time", keep="first").sort_values("event_time").reset_index(drop=True)
    p = path(dataset, symbol)
    p.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(p, index=False)
    return df
