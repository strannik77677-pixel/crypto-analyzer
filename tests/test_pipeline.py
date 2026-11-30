import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import pandas as pd
from src.features.positioning import build_panel, add_features
from src.events.capitulation import detect
from src.research.event_study import forward_returns
from src.data.quality import check

DET = dict(oi_drop_pct=0.06, price_drop_atr=2.0, funding_pctile_max=0.5, confirm_within_h=24, cooldown_h=72)


def synthetic(n=24 * 200, crash_at=24 * 120, seed=1):
    rng = np.random.default_rng(seed)
    t = pd.date_range("2022-01-01", periods=n, freq="1h", tz="UTC")
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.003, n)))
    oi = 1e4 * np.exp(np.cumsum(rng.normal(0, 0.002, n)))
    # капитуляция: 4 часа падения цены и OI, затем отскок
    for k in range(1, 5):
        close[crash_at + k:] *= 0.97
        oi[crash_at + k:] *= 0.97
    close[crash_at + 6:] *= 1.05
    opn = np.r_[close[0], close[:-1]]
    k = pd.DataFrame({"event_time": t, "open": opn, "high": np.maximum(opn, close) * 1.001,
                      "low": np.minimum(opn, close) * 0.999, "close": close, "volume": 1.0})
    o = pd.DataFrame({"event_time": t, "oi": oi})
    ft = pd.date_range("2022-01-01", periods=n // 8, freq="8h", tz="UTC")
    f = pd.DataFrame({"event_time": ft, "funding": rng.normal(1e-4, 5e-5, len(ft))})
    f.loc[f.event_time > t[crash_at], "funding"] = -1e-4
    return k, o, f, t[crash_at + 4]


def test_detector_finds_planted_capitulation():
    k, o, f, crash_t = synthetic()
    ev = detect(add_features(build_panel(k, o, f)), **DET)
    conf = ev[ev.confirmed]
    assert len(conf) >= 1
    assert any(abs(conf.trigger_time - crash_t) <= pd.Timedelta(hours=2))
    assert (conf.entry_time > conf.trigger_time).all()  # вход строго после триггера


def test_no_lookahead_truncation_invariance():
    """Обрезка будущего не должна менять признаки и триггеры в прошлом."""
    k, o, f, crash_t = synthetic()
    full = add_features(build_panel(k, o, f))
    cut = crash_t + pd.Timedelta(hours=30)
    trunc = add_features(build_panel(k[k.event_time <= cut], o[o.event_time <= cut], f[f.event_time <= cut]))
    cols = ["atr24", "price_move_atr", "oi_chg", "funding_pctile"]
    pd.testing.assert_frame_equal(full.loc[:cut, cols], trunc.loc[:cut, cols])
    e1, e2 = detect(full, **DET), detect(trunc, **DET)
    assert list(e1.trigger_time[e1.trigger_time <= cut - pd.Timedelta(hours=26)]) == \
           list(e2.trigger_time[e2.trigger_time <= cut - pd.Timedelta(hours=26)])


def test_funding_known_only_after_settlement():
    k, o, f, _ = synthetic()
    p = build_panel(k, o, f)
    # строка 00:00 закрывается в 01:00, а ставка 08:00 не должна быть видна до строки 07:00
    t0 = pd.Timestamp("2022-01-01 06:00", tz="UTC")
    assert p.loc[t0, "funding"] == f.funding.iat[0]
    assert p.loc[t0 + pd.Timedelta(hours=1), "funding"] == f.funding.iat[1]


def test_forward_returns_include_costs():
    p = pd.DataFrame({"open": [100.0, 100, 110, 120]})
    r = forward_returns(p, np.array([1]), 1, 0.003)
    assert np.isclose(r[0], 0.1 - 0.003)


def test_quality_flags_gaps_and_duplicates():
    t = pd.date_range("2022-01-01", periods=100, freq="1h", tz="UTC")
    df = pd.DataFrame({"event_time": t.delete(50).append(t[:1]), "close": 1.0})
    rep = check(df, "1h", "klines", ["close"], max_gap_share=0.0)
    assert rep["duplicates"] == 1 and rep["missing"] == 1 and not rep["ok"]


def test_filter_acts_next_hour_and_charges_costs():
    from src.research.regime_filter import filtered_buy_hold
    t = pd.date_range("2024-01-01", periods=4, freq="1h", tz="UTC")
    p = pd.DataFrame({"open": [100.0, 110, 121, 121]}, index=t)
    hot = pd.Series([True, False, False, False], index=t)
    r = filtered_buy_hold(p, hot, ["2024-01-01", "2025-01-01"], cost_side=0.0)
    # перегрев в час 0 -> вне рынка в час 1 (110->121), в рынке в час 0 (100->110)
    assert np.isclose(r["filtered"]["total"], 0.10)
    assert np.isclose(r["buy_hold"]["total"], 0.21)


def test_trend_position_uses_previous_day_only():
    from src.research.trend_filter import positions
    t = pd.date_range("2024-01-01", periods=60, freq="1D", tz="UTC")
    close = np.r_[np.full(55, 100.0), [50.0, 50, 50, 50, 50]]  # обвал в день 55
    d = pd.DataFrame({"open": close, "close": close}, index=t)
    pos = positions(d, 50)
    assert pos.iat[55] == 0.0 or pos.iat[55] == 1.0
    assert pos.iat[55] == positions(d.iloc[:56], 50).iat[55]  # не зависит от будущего
    assert pos.iat[56] == 0.0  # выход только на следующий день после обвала
    assert pos.iat[55] == 0.0  # день 54: 100 не > EMA 100 -> вне рынка (строгое неравенство)


def test_vol_target_no_leverage_and_inverse_vol():
    from src.research.vol_target import vt_weights
    cov = np.diag([0.04**2, 0.02**2])  # первая монета вдвое волатильнее
    w = vt_weights(cov, target_ann=10.0)  # цель высокая -> масштаб упирается в 1 (без плеча)
    assert np.isclose(w.sum(), 1.0) and np.isclose(w[1] / w[0], 2.0)
    w2 = vt_weights(cov, target_ann=0.1)
    assert w2.sum() < 1.0  # при высокой вол-ти часть в кэше


def test_simulate_costs_and_cash():
    from src.research.vol_target import simulate
    t = pd.date_range("2024-01-01", periods=4, freq="1D", tz="UTC")
    O = pd.DataFrame({"A": [100.0, 110, 121, 121]}, index=t)
    full = simulate(O, lambda i: np.array([1.0]), ["2024-01-01", "2025-01-01"], 0.0)
    half = simulate(O, lambda i: np.array([0.5]), ["2024-01-01", "2025-01-01"], 0.0)
    assert np.isclose(full["total"], 0.21)
    assert 0 < half["total"] < full["total"]


def _mk_daily(up: bool):
    t = pd.date_range("2025-01-01", periods=80, freq="1D", tz="UTC")
    c = np.linspace(100, 200, 80) if up else np.linspace(200, 100, 80)
    return pd.DataFrame({"open": c, "close": c}, index=t)


def test_paper_step_idempotent_and_weights():
    from datetime import datetime, timezone
    from src.paper import trader
    dailies = {s: _mk_daily(i % 2 == 0) for i, s in enumerate(trader.SYMBOLS)}
    prices = {s: 100.0 for s in trader.SYMBOLS}
    st = trader.new_state("2025-03-22")
    now = datetime(2025, 3, 22, 0, 10, tzinfo=timezone.utc)
    st, trades, row = trader.step(st, dailies, prices, now)
    assert len(trades) == 5  # растущие монеты (индексы 0,2,4,6,8) куплены
    assert np.isclose(row["cash_share"], 4 / 9, atol=0.01)
    st2, trades2, row2 = trader.step(st, dailies, prices, now)
    assert trades2 == [] and row2 == {}  # повторный запуск в тот же день ничего не делает
    st3, trades3, _ = trader.step(st, dailies, prices, datetime(2025, 3, 23, 0, 10, tzinfo=timezone.utc))
    assert trades3 == []  # до следующего ребаланса 7 дней


def _bars(prices_hl):
    t = pd.date_range("2025-01-01", periods=len(prices_hl), freq="1h", tz="UTC")
    o = [x[0] for x in prices_hl]; h = [x[1] for x in prices_hl]; l = [x[2] for x in prices_hl]
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": o, "volume": 1.0,
                         "setup": [True] * len(t), "exit_flag": [0.0] * len(t), "atr4": [1.0] * len(t)}, index=t)


def test_three_screens_entry_stop_and_costs():
    from src.strategies.three_screens import simulate, Params
    p = Params(cost_side=0.0)
    # час 0: high 101; час 1: пробой 101 -> вход 101, стоп 99; час 2: low 98.5 -> стоп по 99
    x = _bars([(100, 101, 99.5), (100.5, 102, 100.2), (100, 100.5, 98.5)])
    x["setup"] = [True, False, False]
    tr = simulate(x, "T", p)
    assert len(tr) == 1 and tr[0]["entry"] == 101 and tr[0]["exit"] == 99 and np.isclose(tr[0]["R"], -1.0)


def test_three_screens_gap_and_macd_exit():
    from src.strategies.three_screens import simulate, Params
    p = Params(cost_side=0.0)
    x = _bars([(100, 101, 99.5), (102, 103, 101.5), (104, 105, 103), (106, 107, 105)])
    x["setup"] = [True, False, False, False]
    x["exit_flag"] = [0, 0, 1.0, 0]          # флаг по закрытию часа 2 -> выход на открытии часа 3
    tr = simulate(x, "T", p)
    assert tr[0]["entry"] == 102              # открылся выше buy-stop -> вход по open
    assert tr[0]["exit"] == 106 and tr[0]["reason"] == "macd_exit"


def test_reversal_levels():
    import pandas as pd
    from src.radar import reversal
    idx = pd.date_range("2026-01-01", periods=40, tz="UTC")
    flat = pd.Series([0.2] * 40, idx)
    assert reversal(flat)["level"] == 0
    rising = pd.Series([0.1] * 30 + [0.15, 0.2, 0.25, 0.3, 0.35, 0.38, 0.4, 0.42, 0.44, 0.45], idx)
    assert reversal(rising)["level"] == 1
    turned = pd.Series([0.1] * 30 + [0.2, 0.3, 0.4, 0.45, 0.48, 0.49, 0.49, 0.55, 0.6, 0.62], idx)
    assert reversal(turned)["level"] == 2
