"""H005: размер позиции по волатильности.  python scripts/run_h005.py"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd, yaml
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from src.data import storage
from src.research.trend_filter import daily
from src.research.vol_target import panel_daily, cov_known_at_open, vt_weights, simulate, VOL_N
from src.research.event_study import in_split
from src.research.report import _img

SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT", "DOGEUSDT"]


def main():
    cfg = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
    cost_side = (cfg["costs"]["fee_roundtrip"] + cfg["costs"]["slippage_roundtrip"]) / 2
    O, C = panel_daily({s: daily(storage.load("klines_1h", s).set_index("event_time")) for s in SYMBOLS})
    cov = cov_known_at_open(C)
    n = len(SYMBOLS)
    # цель: медиана 30д волатильности равновесного портфеля на train
    ew_r = C.pct_change().mean(axis=1)
    ew_vol = ew_r.rolling(VOL_N).std() * np.sqrt(365)
    target = float(ew_vol[in_split(ew_vol.index, cfg["splits"]["train"])].median())

    def ew(t):
        return np.full(n, 1 / n)

    def vt(t):
        c = cov.iloc[t]
        return None if not isinstance(c, np.ndarray) or np.isnan(c).any() else vt_weights(c, target)

    rows, figs = [], []
    for name in ["train", "valid"]:
        split = cfg["splits"][name]
        res = {"equal_weight": simulate(O, ew, split, cost_side), "vol_target": simulate(O, vt, split, cost_side)}
        fig, ax = plt.subplots(figsize=(10, 3))
        for k, c in [("equal_weight", "#888"), ("vol_target", "#1f77b4")]:
            ax.plot(res[k]["_eq"], label=k, color=c)
            rows.append({"split": name, "variant": k, **{x: y for x, y in res[k].items() if x != "_eq"}})
        ax.set_yscale("log"); ax.legend(); ax.set_title(f"Портфель 9 монет, {name}")
        figs.append(_img(fig))
    df = pd.DataFrame(rows)
    v = df[df.split == "valid"].set_index("variant")
    ok = abs(v.at["vol_target", "max_dd"]) <= 0.75 * abs(v.at["equal_weight", "max_dd"]) and \
         v.at["vol_target", "calmar"] > v.at["equal_weight", "calmar"]
    verdict = {"pass": bool(ok), "target_vol": round(target, 3)}
    out = ROOT / "reports"
    df.to_csv(out / "H005_results.csv", index=False)
    (out / "H005.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<style>body{{font-family:system-ui;max-width:1000px;margin:auto;padding:12px}}img{{max-width:100%}}table{{border-collapse:collapse;font-size:13px}}td,th{{border:1px solid #ddd;padding:3px 6px}}</style>'
        f'<h1>H005: размер позиции по волатильности</h1><h2 style="color:{"#1a7f37" if ok else "#cf222e"}">Гипотеза {"ПРОЙДЕНА" if ok else "НЕ ПРОЙДЕНА"}</h2>'
        f'<p>Целевая волатильность (с train): {target:.0%} годовых. Без плеча, ребаланс 7 дней, издержки 0.15% от оборота.</p>'
        f'{df.to_html(index=False, float_format=lambda x: f"{x:.3f}")}{"".join(figs)}', encoding="utf-8")
    print(df.round(3).to_string(index=False)); print(json.dumps(verdict, ensure_ascii=False))


if __name__ == "__main__":
    main()
