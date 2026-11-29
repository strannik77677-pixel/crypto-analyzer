"""H007: кросс-секционный моментум, топ-3 из 9 по доходности за 28 дней.  python scripts/run_h007.py"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd, yaml
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from src.data import storage
from src.research.trend_filter import daily, sharpe_diff_ci
from src.research.vol_target import panel_daily, simulate
from src.research.report import _img

SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT", "DOGEUSDT"]
LOOKBACK, TOP = 28, 3  # зафиксировано в HYPOTHESES.md


def momentum_weights(C: pd.DataFrame) -> np.ndarray:
    """Вес на день D: топ-3 по доходности close[D-1]/close[D-1-28]. Известно на открытии D."""
    mom = (C / C.shift(LOOKBACK) - 1).shift(1).to_numpy()
    W = np.zeros_like(mom)
    for t in range(len(mom)):
        if np.isnan(mom[t]).any():
            W[t] = 1 / mom.shape[1]  # до прогрева — как база
            continue
        W[t, np.argsort(-mom[t])[:TOP]] = 1 / TOP
    return W


def main():
    cfg = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
    cost_side = (cfg["costs"]["fee_roundtrip"] + cfg["costs"]["slippage_roundtrip"]) / 2
    O, C = panel_daily({s: daily(storage.load("klines_1h", s).set_index("event_time")) for s in SYMBOLS})
    W = momentum_weights(C)
    n = len(SYMBOLS)
    rows, figs = [], []
    for name in ["train", "valid"]:
        split = cfg["splits"][name]
        res = {"equal_weight": simulate(O, lambda t: np.full(n, 1 / n), split, cost_side),
               "momentum_top3": simulate(O, lambda t: W[t], split, cost_side)}
        r = {k: np.diff(np.r_[1.0, v["_eq"]]) / np.r_[1.0, v["_eq"][:-1]] for k, v in res.items()}
        lo, hi = sharpe_diff_ci(r["momentum_top3"], r["equal_weight"], 2000, cfg["stats"]["seed"])
        fig, ax = plt.subplots(figsize=(10, 3))
        for k, c in [("equal_weight", "#888"), ("momentum_top3", "#1f77b4")]:
            ax.plot(res[k]["_eq"], label=k, color=c)
            rows.append({"split": name, "variant": k, **{x: y for x, y in res[k].items() if x != "_eq"},
                         "sharpe_diff_ci": f"[{lo:.2f}; {hi:.2f}]" if k != "equal_weight" else ""})
        ax.set_yscale("log"); ax.legend(); ax.set_title(f"H007 {name}")
        figs.append(_img(fig))
    df = pd.DataFrame(rows)
    v = df[df.split == "valid"].set_index("variant")
    ok = bool(v.at["momentum_top3", "total"] > v.at["equal_weight", "total"] and
              v.at["momentum_top3", "calmar"] > v.at["equal_weight", "calmar"])
    out = ROOT / "reports"
    df.to_csv(out / "H007_results.csv", index=False)
    (out / "H007.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<style>body{{font-family:system-ui;max-width:1000px;margin:auto;padding:12px}}img{{max-width:100%}}table{{border-collapse:collapse;font-size:13px;display:block;overflow-x:auto}}td,th{{border:1px solid #ddd;padding:3px 6px}}</style>'
        f'<h1>H007: моментум топ-{TOP} из 9 ({LOOKBACK} дней)</h1><h2 style="color:{"#1a7f37" if ok else "#cf222e"}">Гипотеза {"ПРОЙДЕНА" if ok else "НЕ ПРОЙДЕНА"}</h2>'
        f'<p>Критерий: на valid доходность и Calmar выше равных весов. С издержками.</p>'
        f'{df.to_html(index=False, float_format=lambda x: f"{x:.3f}")}{"".join(figs)}', encoding="utf-8")
    print(df.round(3).to_string(index=False)); print(json.dumps({"pass": ok}))


if __name__ == "__main__":
    main()
