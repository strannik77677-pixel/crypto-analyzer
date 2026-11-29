"""Признаки для мета-фильтра. Строка t использует только данные, известные к закрытию часа t."""
import numpy as np
import pandas as pd

from src import indicators as I

FEATURES = ["rsi_1h", "rsi_4h", "stoch_4h", "adx_1d", "di_diff_1d", "atr4_pct", "dist_ema50_1d",
            "macd_slope_1d", "vwap_dist", "vol_z24", "obv_slope24", "ret_24h", "ret_7d", "btc_up", "hour"]


def hourly_features(h1: pd.DataFrame, btc_up: pd.Series | None = None) -> pd.DataFrame:
    c, h, l, v = h1["close"], h1["high"], h1["low"], h1["volume"]
    f = pd.DataFrame(index=h1.index)
    f["rsi_1h"] = I.rsi(c, 14)
    f["vwap_dist"] = c / I.vwap(h, l, c, v) - 1
    lv = np.log1p(v)
    f["vol_z24"] = (lv.rolling(24).mean() - lv.rolling(24 * 30).mean()) / lv.rolling(24 * 30).std()
    f["obv_slope24"] = I.obv(c, v).diff(24) / v.rolling(24).sum()
    f["ret_24h"] = c / c.shift(24) - 1
    f["ret_7d"] = c / c.shift(168) - 1
    f["hour"] = h1.index.hour

    h4 = I.resample_ohlcv(h1, "4h", 4)
    four = pd.DataFrame({"rsi_4h": I.rsi(h4["close"], 14),
                         "stoch_4h": I.stochastic(h4["high"], h4["low"], h4["close"])["k"],
                         "atr4_pct": I.atr(h4["high"], h4["low"], h4["close"]) / h4["close"]})
    f = f.join(I.align_closed(four, "4h", h1.index))

    d1 = I.resample_ohlcv(h1, "1D", 23)
    a = I.adx(d1["high"], d1["low"], d1["close"])
    hist = I.macd(d1["close"])["hist"]
    daily = pd.DataFrame({"adx_1d": a["adx"], "di_diff_1d": a["plus_di"] - a["minus_di"],
                          "dist_ema50_1d": d1["close"] / I.ema(d1["close"], 50) - 1,
                          "macd_slope_1d": (hist - hist.shift(1)) / d1["close"]})
    f = f.join(I.align_closed(daily, "1D", h1.index))
    f["btc_up"] = btc_up.reindex(h1.index) if btc_up is not None else np.nan
    return f[FEATURES]


def btc_regime(btc_h1: pd.DataFrame) -> pd.Series:
    d1 = I.resample_ohlcv(btc_h1, "1D", 23)
    up = (d1["close"] > I.ema(d1["close"], 50)).astype(float).where(I.ema(d1["close"], 50).notna())
    return I.align_closed(up.to_frame("btc_up"), "1D", btc_h1.index)["btc_up"]


def features_at_entry(trades: pd.DataFrame, feats: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Для сделки со входом в часе t берём признаки строки t−1 (закрытие часа перед входом)."""
    rows = []
    for tr in trades.itertuples():
        f = feats[tr.symbol]
        pos = f.index.get_indexer([pd.Timestamp(tr.entry_time)])[0]
        rows.append(f.iloc[pos - 1].to_numpy() if pos > 0 else np.full(len(FEATURES), np.nan))
    return pd.DataFrame(rows, columns=FEATURES, index=trades.index)
