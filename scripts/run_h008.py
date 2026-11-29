"""H008: «Три экрана» Элдера.  python scripts/run_h008.py"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd, yaml
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from src.data import storage
from src.research.event_study import in_split
from src.research.report import _img
from src.strategies.three_screens import Params, prepare, simulate, equity_curve

SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT", "DOGEUSDT"]


def stats(t: pd.DataFrame, rng) -> dict:
    if len(t) == 0:
        return {"trades": 0}
    R = t["R"].to_numpy()
    boots = rng.choice(R, size=(5000, len(R)), replace=True).mean(axis=1)
    eq = equity_curve(t)
    e = eq["equity"].to_numpy()
    wins, losses = R[R > 0].sum(), -R[R < 0].sum()
    return {"trades": len(t), "mean_R": R.mean(), "ci_low": np.percentile(boots, 2.5), "ci_high": np.percentile(boots, 97.5),
            "win_rate": (R > 0).mean(), "profit_factor": wins / losses if losses else np.nan,
            "avg_hours": t["hours"].mean(), "equity_total": e[-1] - 1,
            "max_dd": (e / np.maximum.accumulate(e) - 1).min(),
            "stop_share": t["reason"].str.startswith("stop").mean()}


def main():
    cfg = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
    p = Params()
    rows = []
    for s in SYMBOLS:
        k = storage.load("klines_1h", s).set_index("event_time")
        rows += simulate(prepare(k, p), s, p)
    T = pd.DataFrame(rows)
    rng = np.random.default_rng(cfg["stats"]["seed"])
    res, per_coin, figs = [], [], []
    for name in ["train", "valid"]:
        t = T[in_split(T["entry_time"], cfg["splits"][name])]
        res.append({"split": name, **stats(t, rng)})
        for s, g in t.groupby("symbol"):
            per_coin.append({"split": name, "coin": s[:-4], "trades": len(g), "mean_R": g["R"].mean(), "win_rate": (g["R"] > 0).mean()})
        if len(t):
            eq = equity_curve(t)
            fig, ax = plt.subplots(figsize=(10, 3))
            ax.plot(eq["exit_time"], eq["equity"], color="#1f77b4"); ax.axhline(1, color="#999", lw=.7)
            ax.set_title(f"H008 {name}: капитал при риске 0.5% на сделку"); figs.append(_img(fig))
    res, per_coin = pd.DataFrame(res), pd.DataFrame(per_coin)
    v = res.set_index("split").loc["valid"]
    ok = bool(v["trades"] >= 30 and v["mean_R"] > 0 and v["ci_low"] > 0)
    out = ROOT / "reports"
    T.to_csv(out / "H008_trades.csv", index=False); res.to_csv(out / "H008_results.csv", index=False)
    (out / "H008.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<style>body{{font-family:system-ui;max-width:1000px;margin:auto;padding:12px}}img{{max-width:100%}}table{{border-collapse:collapse;font-size:13px;display:block;overflow-x:auto}}td,th{{border:1px solid #ddd;padding:3px 6px}}</style>'
        f'<h1>H008: «Три экрана» Элдера</h1><h2 style="color:{"#1a7f37" if ok else "#cf222e"}">Гипотеза {"ПРОЙДЕНА" if ok else "НЕ ПРОЙДЕНА"}</h2>'
        f'<p>Критерий: на valid ≥30 сделок, средний R после издержек > 0, нижняя граница 95% bootstrap > 0.</p>'
        f'{res.to_html(index=False, float_format=lambda x: f"{x:.3f}")}{"".join(figs)}'
        f'<h2>По монетам</h2>{per_coin.to_html(index=False, float_format=lambda x: f"{x:.3f}")}', encoding="utf-8")
    pd.set_option("display.width", 220)
    print(res.round(3).to_string(index=False)); print(per_coin.round(2).to_string(index=False))
    print(T.groupby("reason").size().to_string()); print(json.dumps({"pass": ok}))


if __name__ == "__main__":
    main()
