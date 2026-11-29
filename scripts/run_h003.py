"""H003: дневной тренд-фильтр EMA50.  python scripts/run_h003.py [--final]"""
import sys, argparse, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pandas as pd, yaml
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import numpy as np
from src.data import storage
from src.features.positioning import build_panel
from src.research.trend_filter import daily, backtest, sharpe_diff_ci
from src.research.report import _img

EMA_N = 50  # зафиксировано в HYPOTHESES.md


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--final", action="store_true"); a = ap.parse_args()
    cfg = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
    cost_side = (cfg["costs"]["fee_roundtrip"] + cfg["costs"]["slippage_roundtrip"]) / 2
    rows, sens, figs = [], [], []
    for s in cfg["symbols"]:
        p = build_panel(storage.load("klines_1h", s), storage.load("oi_1h", s), storage.load("funding", s))
        d = daily(p)
        for name, split in cfg["splits"].items():
            if name == "test" and not a.final:
                continue
            bt = backtest(d, EMA_N, split, cost_side)
            lo, hi = sharpe_diff_ci(bt["trend"]["_net"], bt["buy_hold"]["_net"], 2000, cfg["stats"]["seed"])
            for k, v in bt.items():
                rows.append({"symbol": s, "split": name, "variant": k,
                             **{x: y for x, y in v.items() if x != "_net"},
                             "sharpe_diff_ci": f"[{lo:.2f}; {hi:.2f}]" if k == "trend" else ""})
            if name == "valid":
                fig, ax = plt.subplots(figsize=(10, 3))
                for k, c in [("buy_hold", "#888"), ("trend", "#1f77b4")]:
                    ax.plot(np.cumprod(1 + bt[k]["_net"]), label=k, color=c)
                ax.set_yscale("log"); ax.legend(); ax.set_title(f"{s} valid 2024–2025")
                figs.append(_img(fig))
        for n in [20, 30, 50, 100, 200]:  # справочно, только train
            t = backtest(d, n, cfg["splits"]["train"], cost_side)
            sens.append({"symbol": s, "ema": n, "trend_calmar": t["trend"]["calmar"], "bh_calmar": t["buy_hold"]["calmar"],
                         "trend_dd": t["trend"]["max_dd"], "bh_dd": t["buy_hold"]["max_dd"]})
    res, sens = pd.DataFrame(rows), pd.DataFrame(sens)
    v = res[res.split == "valid"].pivot(index="symbol", columns="variant", values=["max_dd", "calmar"])
    ok = (v[("max_dd", "trend")].abs() <= 0.75 * v[("max_dd", "buy_hold")].abs()) & \
         (v[("calmar", "trend")] > v[("calmar", "buy_hold")])
    verdict = {"pass": int(ok.sum()) >= 2, "passed_symbols": ok[ok].index.tolist()}
    out = ROOT / "reports"
    res.to_csv(out / "H003_results.csv", index=False); sens.to_csv(out / "H003_sensitivity.csv", index=False)
    fmt = lambda df: df.to_html(index=False, float_format=lambda x: f"{x:.3f}")
    (out / "H003.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<style>body{{font-family:system-ui;max-width:1000px;margin:auto;padding:12px}}img{{max-width:100%}}table{{border-collapse:collapse;font-size:13px;display:block;overflow-x:auto}}td,th{{border:1px solid #ddd;padding:3px 6px}}</style>'
        f'<h1>H003: дневной тренд-фильтр EMA{EMA_N}</h1><h2 style="color:{"#1a7f37" if verdict["pass"] else "#cf222e"}">'
        f'Гипотеза {"ПРОЙДЕНА" if verdict["pass"] else "НЕ ПРОЙДЕНА"}: {", ".join(verdict["passed_symbols"]) or "никто"}</h2>'
        f'<p>Критерий: на valid MaxDD фильтра ≤ 75% от buy&hold и Calmar выше, в 2 из 3 монет. С издержками.</p>'
        f'{fmt(res)}{"".join(figs)}<h2>Чувствительность (train, справочно)</h2>{fmt(sens)}', encoding="utf-8")
    pd.set_option("display.width", 220)
    print(res.drop(columns=["switches"]).round(3).to_string(index=False))
    print(sens.round(3).to_string(index=False)); print(json.dumps(verdict, ensure_ascii=False))


if __name__ == "__main__":
    main()
