"""Ежечасный снимок деривативов Hyperliquid в собственный архив (долгой бесплатной истории OI нет ни у кого).

python scripts/collect_derivs.py <папка_архива>
Пишет <папка>/derivs/hyperliquid_YYYY-MM.csv: одна строка на монету в час. Повторный запуск в тот же час не дублирует."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

COINS = ["BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "LINK", "AVAX", "DOGE"]
FIELDS = ["funding", "openInterest", "markPx", "oraclePx", "premium", "dayNtlVlm"]


def snapshot(now: datetime) -> pd.DataFrame:
    meta, ctxs = requests.post("https://api.hyperliquid.xyz/info", json={"type": "metaAndAssetCtxs"}, timeout=15).json()
    names = [u["name"] for u in meta["universe"]]
    hour = now.replace(minute=0, second=0, microsecond=0)
    rows = []
    for c in COINS:
        if c not in names:
            continue
        x = ctxs[names.index(c)]
        rows.append({"hour_utc": hour.strftime("%Y-%m-%d %H:00"), "fetched_at": now.strftime("%Y-%m-%d %H:%M:%S"),
                     "coin": c, **{f: (float(x[f]) if x.get(f) is not None else None) for f in FIELDS}})
    return pd.DataFrame(rows)


def append(store: Path, df: pd.DataFrame, now: datetime) -> Path:
    p = store / "derivs" / f"hyperliquid_{now:%Y-%m}.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        old = pd.read_csv(p)
        df = df[~df.set_index(["hour_utc", "coin"]).index.isin(old.set_index(["hour_utc", "coin"]).index)]
        if df.empty:
            return p
        df = pd.concat([old, df])
    df.to_csv(p, index=False)
    return p


if __name__ == "__main__":
    store = Path(sys.argv[1] if len(sys.argv) > 1 else "store")
    now = datetime.now(timezone.utc)
    p = append(store, snapshot(now), now)
    print(f"Снимок {now:%Y-%m-%d %H:%M} UTC записан в {p} ({len(pd.read_csv(p))} строк в файле)")
