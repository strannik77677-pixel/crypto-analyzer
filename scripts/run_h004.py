"""H004: правило H003 без изменений на новых монетах.  python scripts/run_h004.py"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd, yaml
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from src.data import exchanges, quality
from src.research.trend_filter import daily, backtest, sharpe_diff_ci
from src.research.report import _img

SYMBOLS = ["BNBUSDT", "XRPUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT", "DOGEUSDT"]  # зафиксировано заранее
PERIOD = ["2021-01-01", "2026-01-01"]
EMA_N = 50


def main():
    cfg = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
    cost_side = (cfg["costs"]["fee_roundtrip"] + cfg["costs"]["slippage_roundtrip"]) / 2
    start_ms = int(pd.Timestamp(PERIOD[0], tz="UTC").value // 1_000_000)
    rows, figs, qrep = [], [], []
    for s in SYMBOLS:
        print(f"[{s}] свечи...", flush=True)
        k = exchanges.fetch_klines(s, start_ms)
        qrep.append(quality.check(k, "1h", f"klines_1h {s}", ["open", "high", "low", "close"], jump_limit=0.25))
        d = daily(k.set_index("event_time"))
        bt = backtest(d, EMA_N, PERIOD, cost_side)
        lo, hi = sharpe_diff_ci(bt["trend"]["_net"], bt["buy_hold"]["_net"], 2000, cfg["stats"]["seed"])
        for name, v in bt.items():
            rows.append({"symbol": s, "variant": name, **{x: y for x, y in v.items() if x != "_net"},
                         "sharpe_diff_ci": f"[{lo:.2f}; {hi:.2f}]" if name == "trend" else ""})
        fig, ax = plt.subplots(figsize=(10, 3))
        for name, c in [("buy_hold", "#888"), ("trend", "#1f77b4")]:
            ax.plot(np.cumprod(1 + bt[name]["_net"]), label=name, color=c)
        ax.set_yscale("log"); ax.legend(); ax.set_title(f"{s} 2021–2025")
        figs.append(_img(fig))
    res = pd.DataFrame(rows)
    v = res.pivot(index="symbol", columns="variant", values=["max_dd", "calmar"])
    ok = (v[("max_dd", "trend")].abs() <= 0.75 * v[("max_dd", "buy_hold")].abs()) & \
         (v[("calmar", "trend")] > v[("calmar", "buy_hold")])
    verdict = {"pass": int(ok.sum()) >= 4, "passed_symbols": ok[ok].index.tolist(), "passed": int(ok.sum())}
    out = ROOT / "reports"
    res.to_csv(out / "H004_results.csv", index=False)
    fmt = lambda df: df.to_html(index=False, float_format=lambda x: f"{x:.3f}")
    (out / "H004.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<style>body{{font-family:system-ui;max-width:1000px;margin:auto;padding:12px}}img{{max-width:100%}}table{{border-collapse:collapse;font-size:13px;display:block;overflow-x:auto}}td,th{{border:1px solid #ddd;padding:3px 6px}}</style>'
        f'<h1>H004: EMA{EMA_N} тренд-фильтр на новых монетах</h1><h2 style="color:{"#1a7f37" if verdict["pass"] else "#cf222e"}">'
        f'Гипотеза {"ПРОЙДЕНА" if verdict["pass"] else "НЕ ПРОЙДЕНА"}: {verdict["passed"]} из {len(SYMBOLS)}</h2>'
        f'<p>Критерий: MaxDD ≤ 75% от buy&hold и Calmar выше, минимум в 4 из 6. Период {PERIOD[0]} — {PERIOD[1]}, с издержками. '
        f'Ограничение: монеты-выжившие.</p>{fmt(res)}{"".join(figs)}'
        f'<h2>Качество данных</h2>{pd.DataFrame(qrep).to_html(index=False)}', encoding="utf-8")
    pd.set_option("display.width", 220)
    print(res.drop(columns=["switches"]).round(3).to_string(index=False))
    for q in qrep:
        print(("OK  " if q["ok"] else "BAD ") + q["name"], q["missing"], q["non_positive"])
    print(json.dumps(verdict, ensure_ascii=False))


if __name__ == "__main__":
    main()
