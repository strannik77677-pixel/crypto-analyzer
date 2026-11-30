"""Радар рынка: режим, ширина рынка, волатильность, сила монет, деривативы.
Это описание текущего состояния, а не сигнал: торговое правило остаётся только у стратегии B."""
import numpy as np
import pandas as pd

from src.paper import trader

EMA_FAST, EMA_SLOW = 50, 200


def _ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def coin_table(dailies: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows = []
    for s, d in dailies.items():
        c = d["close"]
        e50, e200 = _ema(c, EMA_FAST), _ema(c, EMA_SLOW)
        r = c.pct_change()
        last = c.iat[-1]
        dist = last / e50.iat[-1] - 1
        hi = c.iloc[-365:].max()
        vol = r.iloc[-30:].std() * np.sqrt(365)
        vol_hist = (r.rolling(30).std() * np.sqrt(365)).iloc[-365:]
        rows.append({
            "symbol": s, "coin": s[:-4], "close": last, "ema50": e50.iat[-1],
            "ema200": e200.iat[-1] if not np.isnan(e200.iat[-1]) else np.nan,
            "dist50": dist,
            "to_signal": max(0.0, e50.iat[-1] / last - 1),     # сколько нужно вырасти до EMA50 (приближённо)
            "ret7": last / c.iat[-8] - 1, "ret28": last / c.iat[-29] - 1,
            "vol30": vol, "vol_pctile": float((vol_hist <= vol).mean()),
            "dd_1y": last / hi - 1, "in": bool(last > e50.iat[-1]),
            "spark": [round(float(x), 6) for x in c.iloc[-90:]],
            "spark_ema": [None if np.isnan(x) else round(float(x), 6) for x in e50.iloc[-90:]],
        })
    t = pd.DataFrame(rows)
    t["rank28"] = t["ret28"].rank(ascending=False).astype(int)
    return t.sort_values("rank28").reset_index(drop=True)


def regime(dailies: dict, table: pd.DataFrame) -> dict:
    btc = dailies["BTCUSDT"]["close"]
    e50, e200 = _ema(btc, EMA_FAST).iat[-1], _ema(btc, EMA_SLOW).iat[-1]
    last = btc.iat[-1]
    breadth = float(table["in"].mean())
    above200 = None if np.isnan(e200) else bool(last > e200)
    if last > e50 and above200 and breadth >= 0.6:
        name, tone, text = "Бычий", "good", "BTC выше EMA50 и EMA200, большинство монет в восходящем тренде."
    elif last < e50 and above200 is False and breadth <= 0.4:
        name, tone, text = "Медвежий", "bad", "BTC ниже EMA50 и EMA200, большинство монет в нисходящем тренде."
    else:
        name, tone, text = "Переходный", "warn", "Сигналы смешанные: тренды по BTC и по рынку не совпадают."
    vol_btc = float(table.loc[table.symbol == "BTCUSDT", "vol30"].iat[0])
    vol_p = float(table.loc[table.symbol == "BTCUSDT", "vol_pctile"].iat[0])
    return {"name": name, "tone": tone, "text": text, "breadth": breadth, "btc": last,
            "btc_vs_ema50": last / e50 - 1, "btc_vs_ema200": None if np.isnan(e200) else last / e200 - 1,
            "btc_vol30": vol_btc, "btc_vol_pctile": vol_p}


def _bybit(coins) -> dict | None:
    import requests
    out = {}
    for c in coins:
        s = c + "USDT"
        t = requests.get("https://api.bybit.com/v5/market/tickers", params={"category": "linear", "symbol": s}, timeout=8).json()
        oi = requests.get("https://api.bybit.com/v5/market/open-interest",
                          params={"category": "linear", "symbol": s, "intervalTime": "1d", "limit": 8}, timeout=8).json()
        if t.get("retCode") != 0 or oi.get("retCode") != 0:
            return None
        x = t["result"]["list"][0]
        ol = [float(v["openInterest"]) for v in oi["result"]["list"]]
        f8 = float(x["fundingRate"])
        out[c] = {"funding_8h": f8, "funding_ann": f8 * 3 * 365,
                  "oi_usd": float(x["openInterestValue"]),
                  "oi_chg7": ol[0] / ol[-1] - 1 if len(ol) >= 2 else None}
    return out


def _hyperliquid(coins) -> dict | None:
    """Hyperliquid (децентрализованная биржа): funding начисляется каждый час; история OI недоступна."""
    import requests
    meta, ctxs = requests.post("https://api.hyperliquid.xyz/info", json={"type": "metaAndAssetCtxs"}, timeout=10).json()
    names = [u["name"] for u in meta["universe"]]
    out = {}
    for c in coins:
        if c not in names:
            continue
        x = ctxs[names.index(c)]
        fh = float(x["funding"])
        out[c] = {"funding_8h": fh * 8, "funding_ann": fh * 24 * 365,
                  "oi_usd": float(x["openInterest"]) * float(x["markPx"]), "oi_chg7": None}
    return out or None


def derivatives(coins=("BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "LINK", "AVAX", "DOGE")) -> dict | None:
    """Funding и OI. Сначала Bybit; если недоступен (облако в США), Hyperliquid."""
    for name, fn in [("Bybit", _bybit), ("Hyperliquid", _hyperliquid)]:
        try:
            rows = fn(coins)
            if rows:
                return {"source": name, "rows": rows}
        except Exception:
            continue
    return None


def history_breadth(dailies: dict, days: int = 365) -> pd.Series:
    """Доля монет выше EMA50 по дням — история ширины рынка."""
    cols = {}
    for s, d in dailies.items():
        cols[s] = (d["close"] > _ema(d["close"], EMA_FAST)).astype(float).where(_ema(d["close"], EMA_FAST).notna())
    b = pd.DataFrame(cols).dropna().mean(axis=1)
    return b.iloc[-days:]


def breadth_from_closes(c: pd.DataFrame, days: int = 365) -> pd.Series:
    """Ширина рынка по таблице дневных закрытий (монеты в колонках)."""
    e = c.ewm(span=EMA_FAST, adjust=False, min_periods=EMA_FAST).mean()
    b = (c > e).astype(float).where(e.notna()).mean(axis=1).dropna()
    return b.iloc[-days:]


def reversal(b: pd.Series, low=0.30, high=0.50, confirm=3, look=60, rise=0.20) -> dict:
    """Сигнал разворота медвежьего рынка по ширине (только закрытые дни).
    0 — нет; 1 — первые признаки: ширина выросла на 20 п.п. за 10 дней со дна < 30%;
    2 — разворот: ширина ≥ 50% три дня подряд, а за последние 60 дней была < 30%."""
    b = b.dropna()
    if len(b) < 15:
        return {"level": 0, "name": "Нет данных", "text": "Мало истории для сигнала.", "breadth": None, "chg10": None}
    cur, chg = float(b.iat[-1]), float(b.iat[-1] - b.iat[-11])
    was_low = bool((b.iloc[-look:] < low).any())
    lvl = 0
    if was_low and (b.iloc[-confirm:] >= high).all():
        lvl = 2
    elif was_low and chg >= rise and float(b.iloc[-11:].min()) < low:
        lvl = 1
    names = ["Сигнала нет", "Первые признаки", "Разворот"]
    texts = [f"Ширина {cur:.0%}, за 10 дней {chg:+.0%}. Рынок пока не разворачивается.",
             f"Ширина выросла на {chg:.0%} со дна до {cur:.0%}. Это ранний признак, часто ложный.",
             f"Больше половины монет выше EMA50 уже {confirm} дня после дна. Похоже на смену режима."]
    if not was_low and lvl == 0:
        texts[0] = f"Ширина {cur:.0%}: рынок не был на дне последние {look} дней, сигнал не применим."
    return {"level": lvl, "name": names[lvl], "text": texts[lvl], "breadth": cur, "chg10": chg}
