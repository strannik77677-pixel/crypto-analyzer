"""Полный прогон H001: данные → качество → признаки → события → event study → отчёт.

python scripts/run_all.py            # train + valid
python scripts/run_all.py --no-download
python scripts/run_all.py --final    # ОДИН раз: открыть test-выборку
"""
import sys, argparse, itertools, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd, yaml
from src.data import storage
from src.features.positioning import build_panel, add_features
from src.events.capitulation import detect
from src.research.event_study import study
from src.research.report import write_report


def load_panel(sym, cfg):
    p = build_panel(storage.load("klines_1h", sym), storage.load("oi_1h", sym), storage.load("funding", sym))
    return add_features(p, cfg["detector"]["window_h"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-download", action="store_true")
    ap.add_argument("--final", action="store_true")
    a = ap.parse_args()
    cfg = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
    if not a.no_download:
        import download
        download.main()
    cost = cfg["costs"]["fee_roundtrip"] + cfg["costs"]["slippage_roundtrip"]
    st, det = cfg["stats"], cfg["detector"]
    H, main_h = cfg["horizons_h"], cfg["main_horizon_h"]

    results, events_all, robust = [], [], []
    panels = {s: load_panel(s, cfg) for s in cfg["symbols"]}
    for s, p in panels.items():
        ev = detect(p, **det)
        ev["symbol"] = s
        events_all.append(ev)
        r = study(p, ev, cfg["splits"], H, cost, st["n_bootstrap"], st["n_permutations"], st["seed"], a.final)
        r["symbol"] = s
        results.append(r)
        # устойчивость: каждый порог ±20%, только train (valid не трогаем при подборе)
        for k1, k2, k3 in itertools.product([0.8, 1, 1.2], repeat=3):
            d = dict(det, oi_drop_pct=det["oi_drop_pct"] * k1, price_drop_atr=det["price_drop_atr"] * k2,
                     funding_pctile_max=det["funding_pctile_max"] * k3)
            rr = study(p, detect(p, **d), {"train": cfg["splits"]["train"]}, [main_h], cost, 500, 500, st["seed"])
            robust.append({"symbol": s, "oi": round(d["oi_drop_pct"], 3), "atr": round(d["price_drop_atr"], 2),
                           "fund": round(d["funding_pctile_max"], 2), "n": rr["n"].iat[0], "mean": rr["mean"].iat[0]})
    res = pd.concat(results, ignore_index=True)
    events = pd.concat(events_all, ignore_index=True)
    robust = pd.DataFrame(robust)

    # вердикт по заранее записанному критерию (valid, main horizon)
    v = res[(res.split == "valid") & (res.horizon_h == main_h)]
    passed = v[(v["n"] >= 5) & (v["mean"] > 0) & (v["ci_low"] > 0) & (v["excess"] > 0)]
    verdict = {
        "passed_symbols": passed["symbol"].tolist(),
        "pass": len(passed) >= 2,
        "rule": f"valid, {main_h}ч: n>=5, среднее>0, нижняя граница 95% CI>0, превышение над базой>0, минимум в 2 из {len(v)} монет",
        "robust_share_positive": float((robust["mean"] > 0).mean()) if robust["mean"].notna().any() else None,
    }
    out = ROOT / "reports"
    out.mkdir(exist_ok=True)
    res.to_csv(out / "H001_results.csv", index=False)
    events.to_csv(out / "H001_events.csv", index=False)
    robust.to_csv(out / "H001_robustness.csv", index=False)
    write_report(out / "H001.html", res, events, robust, verdict, panels, cfg)
    print(v[["symbol", "n", "mean", "ci_low", "ci_high", "excess", "p_value"]].round(4).to_string(index=False))
    print(json.dumps(verdict, ensure_ascii=False))


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "scripts"))
    main()
