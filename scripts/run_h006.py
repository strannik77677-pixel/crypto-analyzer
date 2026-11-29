"""H006: финальный тест.  python scripts/run_h006.py --split valid   (проверка кода)
                            python scripts/run_h006.py --split test    (ОДИН раз)"""
import sys, json, argparse
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd, yaml
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from src.data import storage
from src.research.trend_filter import daily, positions
from src.research.vol_target import panel_daily, cov_known_at_open, vt_weights, simulate, VOL_N
from src.research.event_study import in_split
from src.research.report import _img

SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT", "DOGEUSDT"]
TARGET_MULT, EMA_N = 0.5, 50  # зафиксировано в HYPOTHESES.md


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--split", choices=["valid", "test"], required=True)
    a = ap.parse_args()
    cfg = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
    cost_side = (cfg["costs"]["fee_roundtrip"] + cfg["costs"]["slippage_roundtrip"]) / 2
    dailies = {s: daily(storage.load("klines_1h", s).set_index("event_time")) for s in SYMBOLS}
    O, C = panel_daily(dailies)
    n = len(SYMBOLS)
    cov = cov_known_at_open(C)
    ew_vol = C.pct_change().mean(axis=1).rolling(VOL_N).std() * np.sqrt(365)
    target = TARGET_MULT * float(ew_vol[in_split(ew_vol.index, cfg["splits"]["train"])].median())
    trend = pd.DataFrame({s: positions(dailies[s][["open", "close"]].reindex(O.index), EMA_N) for s in SYMBOLS})
    T = trend.to_numpy()

    def ew(t): return np.full(n, 1 / n)
    def vt(t):
        c = cov.iloc[t]
        return None if not isinstance(c, np.ndarray) or np.isnan(c).any() else vt_weights(c, target)
    def tr(t): return T[t] / n

    split = cfg["splits"][a.split]
    res = {"base_equal": simulate(O, ew, split, cost_side), "A_vol_target": simulate(O, vt, split, cost_side),
           "B_trend_ema50": simulate(O, tr, split, cost_side)}
    days = in_split(O.index, split)
    rows = [{"variant": k, **{x: y for x, y in v.items() if x != "_eq"}} for k, v in res.items()]
    df = pd.DataFrame(rows).set_index("variant")
    b = df.loc["base_equal"]
    verdict = {k: bool(abs(df.at[k, "max_dd"]) <= 0.75 * abs(b["max_dd"]) and df.at[k, "calmar"] > b["calmar"])
               for k in ["A_vol_target", "B_trend_ema50"]}
    period = f"{O.index[days][0].date()} — {O.index[days][-1].date()}"
    fig, ax = plt.subplots(figsize=(10, 3))
    for k, c in [("base_equal", "#888"), ("A_vol_target", "#1f77b4"), ("B_trend_ema50", "#ff7f0e")]:
        ax.plot(O.index[days][:len(res[k]["_eq"])], res[k]["_eq"], label=k, color=c)
    ax.legend(); ax.set_title(f"H006 {a.split}: {period}")
    out = ROOT / "reports"
    df.to_csv(out / f"H006_{a.split}.csv")
    (out / f"H006_{a.split}.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<style>body{{font-family:system-ui;max-width:1000px;margin:auto;padding:12px}}img{{max-width:100%}}table{{border-collapse:collapse;font-size:13px}}td,th{{border:1px solid #ddd;padding:3px 6px}}</style>'
        f'<h1>H006 ({a.split}): {period}</h1><p>Цель вол-ти A: {target:.0%}. Критерий: MaxDD ≤ 75% базы и Calmar выше.</p>'
        f'<p>Итог: {json.dumps(verdict, ensure_ascii=False)}</p>{df.to_html(float_format=lambda x: f"{x:.3f}")}{_img(fig)}',
        encoding="utf-8")
    print(period, f"target={target:.3f}"); print(df.round(3).to_string()); print(json.dumps(verdict))


if __name__ == "__main__":
    main()
