"""H009: ML мета-фильтр для сделок «Трёх экранов».  python scripts/run_h009.py (нужен reports/H008_trades.csv)"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
from src.data import storage
from src.ml.features import hourly_features, btc_regime, features_at_entry
from src.ml.walk_forward import run

SEED = 42


def boot_ci(x, rng, n=5000):
    b = rng.choice(x, size=(n, len(x)), replace=True).mean(axis=1)
    return np.percentile(b, 2.5), np.percentile(b, 97.5)


def main():
    T = pd.read_csv(ROOT / "reports" / "H008_trades.csv", parse_dates=["entry_time", "exit_time"])
    T = T[T["entry_time"] < pd.Timestamp("2026-01-01", tz="UTC")].reset_index(drop=True)  # 2026 закрыт
    h1 = {s: storage.load("klines_1h", s).set_index("event_time") for s in T["symbol"].unique()}
    up = btc_regime(storage.load("klines_1h", "BTCUSDT").set_index("event_time"))
    feats = {s: hourly_features(d, up) for s, d in h1.items()}
    X = features_at_entry(T, feats)
    folds = list(pd.date_range("2022-01-01", "2026-01-01", freq="QS", tz="UTC"))
    rng = np.random.default_rng(SEED)
    summary, oos_all = [], {}
    for kind in ["gbm", "logit"]:
        oos = run(T, X, kind, folds)
        oos_all[kind] = oos
        v = oos[oos["entry_time"] >= pd.Timestamp("2024-01-01", tz="UTC")]
        allR, takeR = v["R"].to_numpy(), v.loc[v["take"], "R"].to_numpy()
        # улучшение: bootstrap по сделкам с сохранением пары (взята/не взята)
        diffs = []
        for _ in range(5000):
            s = v.sample(len(v), replace=True, random_state=int(rng.integers(1e9)))
            if s["take"].any():
                diffs.append(s.loc[s["take"], "R"].mean() - s["R"].mean())
        lo, hi = boot_ci(takeR, rng) if len(takeR) else (np.nan, np.nan)
        summary.append({"model": kind, "oos_trades_24_25": len(v), "taken": len(takeR),
                        "mean_R_all": allR.mean(), "mean_R_taken": takeR.mean() if len(takeR) else np.nan,
                        "ci_low": lo, "ci_high": hi,
                        "uplift": (takeR.mean() - allR.mean()) if len(takeR) else np.nan,
                        "uplift_ci_low": np.percentile(diffs, 2.5), "uplift_ci_high": np.percentile(diffs, 97.5),
                        "auc_mean_24_25": v.groupby("fold")["auc"].first().mean(),
                        "auc_mean_22_23": oos[oos["entry_time"] < pd.Timestamp("2024-01-01", tz="UTC")].groupby("fold")["auc"].first().mean()})
    S = pd.DataFrame(summary)
    g = S.set_index("model").loc["gbm"]
    ok = bool(g["taken"] >= 30 and g["mean_R_taken"] > 0 and g["ci_low"] > 0 and g["uplift"] > 0 and g["uplift_ci_low"] > 0)
    out = ROOT / "reports"
    S.to_csv(out / "H009_results.csv", index=False)
    oos_all["gbm"].to_csv(out / "H009_oos_gbm.csv", index=False)
    folds_tbl = oos_all["gbm"].groupby("fold").agg(trades=("R", "size"), taken=("take", "sum"), auc=("auc", "first"),
                                                   R_all=("R", "mean")).reset_index()
    folds_tbl["R_taken"] = oos_all["gbm"][oos_all["gbm"]["take"]].groupby("fold")["R"].mean().values
    (out / "H009.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<style>body{{font-family:system-ui;max-width:1000px;margin:auto;padding:12px}}table{{border-collapse:collapse;font-size:13px;display:block;overflow-x:auto}}td,th{{border:1px solid #ddd;padding:3px 6px}}</style>'
        f'<h1>H009: ML мета-фильтр для «Трёх экранов»</h1><h2 style="color:{"#1a7f37" if ok else "#cf222e"}">Гипотеза {"ПРОЙДЕНА" if ok else "НЕ ПРОЙДЕНА"}</h2>'
        f'<p>Purged walk-forward по кварталам, эмбарго 7 дней. Решающая модель — градиентный бустинг, выборка OOS 2024–2025.</p>'
        f'{S.to_html(index=False, float_format=lambda x: f"{x:.3f}")}<h2>Кварталы (бустинг)</h2>'
        f'{folds_tbl.to_html(index=False, float_format=lambda x: f"{x:.3f}")}', encoding="utf-8")
    pd.set_option("display.width", 250)
    print(S.round(3).T.to_string()); print(folds_tbl.round(3).to_string(index=False)); print(json.dumps({"pass": ok}))


if __name__ == "__main__":
    main()
