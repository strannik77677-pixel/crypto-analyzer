"""H002: перегрев лонгов как фильтр риска.  python scripts/run_h002.py [--final]"""
import sys, argparse, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pandas as pd, yaml
from src.data import storage
from src.features.positioning import build_panel, add_features
from src.research.regime_filter import hot_mask, conditional_study, filtered_buy_hold

FUND_MIN, OI7_MIN, H = 0.9, 0.8, 72  # зафиксировано в HYPOTHESES.md до запуска


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--final", action="store_true"); a = ap.parse_args()
    cfg = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
    cost_side = (cfg["costs"]["fee_roundtrip"] + cfg["costs"]["slippage_roundtrip"]) / 2
    cond, bh = [], []
    for s in cfg["symbols"]:
        p = add_features(build_panel(storage.load("klines_1h", s), storage.load("oi_1h", s), storage.load("funding", s)))
        hot = hot_mask(p, FUND_MIN, OI7_MIN)
        c = conditional_study(p, hot, cfg["splits"], H, cfg["stats"]["n_bootstrap"] // 5, cfg["stats"]["seed"], a.final)
        c.insert(0, "symbol", s); cond.append(c)
        for name, split in cfg["splits"].items():
            if name == "test" and not a.final:
                continue
            for k, v in filtered_buy_hold(p, hot, split, cost_side).items():
                bh.append({"symbol": s, "split": name, "variant": k, **v})
    cond, bh = pd.concat(cond, ignore_index=True), pd.DataFrame(bh)
    v = cond[cond.split == "valid"]
    passed = v[(v["diff"] < 0) & (v["ci_high"] < 0)]
    verdict = {"pass": len(passed) >= 2, "passed_symbols": passed.symbol.tolist()}
    out = ROOT / "reports"; out.mkdir(exist_ok=True)
    cond.to_csv(out / "H002_conditional.csv", index=False); bh.to_csv(out / "H002_buyhold.csv", index=False)
    fmt = lambda d: d.to_html(index=False, float_format=lambda x: f"{x:.4f}")
    (out / "H002.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<style>body{{font-family:system-ui;max-width:1000px;margin:auto;padding:12px}}table{{border-collapse:collapse;font-size:13px;display:block;overflow-x:auto}}td,th{{border:1px solid #ddd;padding:3px 6px}}</style>'
        f'<h1>H002: перегрев лонгов как фильтр</h1><h2 style="color:{"#1a7f37" if verdict["pass"] else "#cf222e"}">'
        f'Гипотеза {"ПРОЙДЕНА" if verdict["pass"] else "НЕ ПРОЙДЕНА"}</h2>'
        f'<p>Перегрев: funding_pctile ≥ {FUND_MIN} и oi7_pctile ≥ {OI7_MIN}. Доходность {H}ч. CI — блочный bootstrap по неделям.</p>'
        f'<h2>Доходность: перегрев против нормы</h2>{fmt(cond)}<h2>Buy&hold с выходом в кэш при перегреве (с издержками)</h2>{fmt(bh)}',
        encoding="utf-8")
    pd.set_option("display.width", 200)
    print(cond.round(4).to_string(index=False)); print(bh.round(3).to_string(index=False))
    print(json.dumps(verdict, ensure_ascii=False))


if __name__ == "__main__":
    main()
