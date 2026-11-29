"""Детектор капитуляции лонгов. Только прошлые данные; вход после подтверждения."""
import numpy as np
import pandas as pd


def detect(p: pd.DataFrame, oi_drop_pct: float, price_drop_atr: float, funding_pctile_max: float,
           confirm_within_h: int = 24, cooldown_h: int = 72, **_) -> pd.DataFrame:
    """Вернуть события: trigger_time, entry_time (открытие свечи входа), entry_price.

    Триггер в строке t: OI упал >= oi_drop_pct, цена упала >= price_drop_atr ATR, funding остыл.
    Подтверждение: первая свеча j в (t, t+confirm] с close > high[t]. Вход по open[j+1].
    """
    trig = ((p["oi_chg"] <= -oi_drop_pct)
            & (p["price_move_atr"] <= -price_drop_atr)
            & (p["funding_pctile"] <= funding_pctile_max)).to_numpy()
    idx = p.index
    close, high, opn = p["close"].to_numpy(), p["high"].to_numpy(), p["open"].to_numpy()
    n = len(p)
    # cooldown считается только от реального входа: неподтверждённый триггер в начале каскада
    # не должен блокировать более поздний (у дна) триггер
    out, last_entry = [], -10**9
    for t in np.flatnonzero(trig):
        if t - last_entry < cooldown_h:
            continue
        j_end = min(t + confirm_within_h, n - 2)
        if t <= last_entry:  # триггер внутри уже открытого входа
            continue
        hit = None
        for j in range(t + 1, j_end + 1):
            if close[j] > high[t]:
                hit = j
                break
        row = {"trigger_time": idx[t], "confirmed": hit is not None,
               "oi_chg": p["oi_chg"].iat[t], "price_move_atr": p["price_move_atr"].iat[t],
               "funding_pctile": p["funding_pctile"].iat[t]}
        if hit is not None and not np.isnan(opn[hit + 1]):
            row.update(entry_i=hit + 1, entry_time=idx[hit + 1], entry_price=opn[hit + 1])
            last_entry = hit + 1
        elif hit is not None:
            row["confirmed"] = False
        out.append(row)
    return pd.DataFrame(out)
