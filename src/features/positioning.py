"""Почасовая панель и признаки перекоса позиций.

Правило времени: строка t = свеча, открытая в t и закрытая в t+1h.
Все признаки строки t используют только то, что известно к t+1h:
  - цена: свечи до t включительно;
  - OI: снимок с отметкой <= t (начало свечи; консервативно);
  - funding: ставки, рассчитанные не позже t+1h.
"""
import numpy as np
import pandas as pd

H = pd.Timedelta(hours=1)


def build_panel(klines: pd.DataFrame, oi: pd.DataFrame, funding: pd.DataFrame) -> pd.DataFrame:
    k = klines[["event_time", "open", "high", "low", "close", "volume"]].sort_values("event_time")
    full = pd.DataFrame({"event_time": pd.date_range(k.event_time.min(), k.event_time.max(), freq="1h")})
    p = full.merge(k, on="event_time", how="left")  # дыры остаются NaN

    o = oi[["event_time", "oi"]].sort_values("event_time")
    p = pd.merge_asof(p, o, on="event_time", direction="backward", tolerance=pd.Timedelta(hours=2))

    f = funding[["event_time", "funding"]].sort_values("event_time").rename(columns={"event_time": "known_at"})
    p["close_time"] = p["event_time"] + H
    p = pd.merge_asof(p, f, left_on="close_time", right_on="known_at", direction="backward")
    return p.drop(columns=["known_at"]).set_index("event_time")


def add_features(p: pd.DataFrame, window_h: int = 4) -> pd.DataFrame:
    p = p.copy()
    prev_close = p["close"].shift(1)
    tr = pd.concat([p["high"] - p["low"], (p["high"] - prev_close).abs(), (p["low"] - prev_close).abs()], axis=1).max(axis=1)
    p["atr24"] = tr.rolling(24, min_periods=20).mean()
    # падение цены за окно в единицах ATR, измеренного ДО окна
    p["price_move_atr"] = (p["close"] - p["close"].shift(window_h)) / p["atr24"].shift(window_h)
    p["oi_chg"] = p["oi"] / p["oi"].shift(window_h) - 1
    # перцентиль текущего funding среди значений за прошлые 90 дней
    p["funding_pctile"] = p["funding"].rolling(24 * 90, min_periods=24 * 30).rank(pct=True)
    # индекс перекоса 0–100: высокий = лонги перегреты (для мониторинга, в детекторе не используется)
    oi_7d = p["oi"] / p["oi"].shift(168) - 1
    p["oi7_pctile"] = oi_7d.rolling(24 * 90, min_periods=24 * 30).rank(pct=True)
    p["skew_index"] = 100 * (p["funding_pctile"] + p["oi7_pctile"]) / 2
    return p
