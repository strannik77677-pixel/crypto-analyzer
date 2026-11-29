"""H010: стратегия B на новых монетах.  python scripts/run_h010.py"""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd, yaml
from src.data import exchanges, storage
from src.research.trend_filter import daily, positions, backtest
from src.research.vol_target import panel_daily, simulate

UNIVERSE = ("LTC BCH DOT XLM EOS XMR TRX XEM XTZ THETA VET UNI ATOM NEO AAVE IOTA SNX FIL ALGO YFI SUSHI COMP MKR "
            "DASH ZEC EGLD KSM UMA REN OMG ONT ICX ZIL WAVES NEAR QTUM BAT HBAR RUNE ENJ CHZ MANA").split()
START = "2021-01-01"


def main():
    cfg = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
    cost_side = (cfg["costs"]["fee_roundtrip"] + cfg["costs"]["slippage_roundtrip"]) / 2
    start_ms = int(pd.Timestamp(START, tz="UTC").value // 1_000_000)
    dailies, missing = {}, {}
    for c in UNIVERSE:
        s = c + "USDT"
        try:
            k = exchanges.fetch_klines(s, start_ms)
        except Exception as e:
            missing[c] = f"нет пары на Binance ({type(e).__name__})"; continue
        if k is None or k.empty:
            missing[c] = "нет данных"; continue
        first, last = k["event_time"].min(), k["event_time"].max()
        if first > pd.Timestamp(START, tz="UTC") + pd.Timedelta(days=3):
            missing[c] = f"история с {first:%Y-%m-%d}"; continue
        if last < pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=3):
            missing[c] = f"торги прекращены {last:%Y-%m-%d}"; continue
        dailies[s] = daily(k.set_index("event_time"))
    print(f"Монет в тесте: {len(dailies)}; исключены: {len(missing)}")
    for c, why in missing.items():
        print(f"  - {c}: {why}")

    O, C = panel_daily(dailies)
    syms = list(dailies)
    n = len(syms)
    T = pd.DataFrame({s: positions(dailies[s][["open", "close"]].reindex(O.index), 50) for s in syms}).to_numpy()
    end = (O.index[-1] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    periods = {"2021–2026": [START, end]}
    periods.update({str(y): [f"{y}-01-01", f"{y + 1}-01-01" if y < 2026 else end] for y in range(2021, 2027)})
    rows = []
    for name, per in periods.items():
        base = simulate(O, lambda t: np.full(n, 1 / n), per, cost_side)
        b = simulate(O, lambda t: T[t] / n, per, cost_side)
        for k, v in [("equal_weight", base), ("strategy_B", b)]:
            rows.append({"period": name, "variant": k, **{x: y for x, y in v.items() if x != "_eq"}})
    R = pd.DataFrame(rows)
    full = R[R.period == "2021–2026"].set_index("variant")
    ok = bool(abs(full.at["strategy_B", "max_dd"]) <= 0.75 * abs(full.at["equal_weight", "max_dd"]) and
              full.at["strategy_B", "calmar"] > full.at["equal_weight", "calmar"])
    per_coin = []
    for s, d in dailies.items():
        bt = backtest(d, 50, periods["2021–2026"], cost_side)
        per_coin.append({"coin": s[:-4], "bh_dd": bt["buy_hold"]["max_dd"], "b_dd": bt["trend"]["max_dd"],
                         "bh_total": bt["buy_hold"]["total"], "b_total": bt["trend"]["total"]})
    P = pd.DataFrame(per_coin)
    share_dd = float((P["b_dd"].abs() < P["bh_dd"].abs()).mean())

    out = ROOT / "reports"
    R.to_csv(out / "H010_results.csv", index=False); P.to_csv(out / "H010_per_coin.csv", index=False)
    summary = {"pass": ok, "coins": len(dailies), "excluded": missing, "share_coins_dd_lower": share_dd,
               "full": {k: {m: float(full.at[k, m]) for m in ["total", "cagr", "max_dd", "calmar", "sharpe", "avg_exposure"]}
                        for k in ["equal_weight", "strategy_B"]},
               "by_year": [{"year": p, **{f"{k}_{m}": float(R[(R.period == p) & (R.variant == k)][m].iat[0])
                                            for k in ["equal_weight", "strategy_B"] for m in ["total", "max_dd"]}}
                           for p in periods if p != "2021–2026"]}
    (out / "H010_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "H010.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f'<style>body{{font-family:system-ui;max-width:1000px;margin:auto;padding:12px}}table{{border-collapse:collapse;font-size:13px;display:block;overflow-x:auto}}td,th{{border:1px solid #ddd;padding:3px 6px}}</style>'
        f'<h1>H010: стратегия B на {len(dailies)} новых монетах</h1><h2 style="color:{"#1a7f37" if ok else "#cf222e"}">Гипотеза {"ПРОЙДЕНА" if ok else "НЕ ПРОЙДЕНА"}</h2>'
        f'<p>Исключены (нет непрерывной истории с 2021 или делистинг): {", ".join(f"{c} ({w})" for c, w in missing.items()) or "нет"}.</p>'
        f'{R.to_html(index=False, float_format=lambda x: f"{x:.3f}")}<h2>По монетам</h2>'
        f'{P.to_html(index=False, float_format=lambda x: f"{x:.3f}")}', encoding="utf-8")
    pd.set_option("display.width", 220)
    print(R.drop(columns=["avg_exposure"]).round(3).to_string(index=False))
    print(f"Доля монет, где фильтр снижает просадку: {share_dd:.0%}"); print(json.dumps({"pass": ok}))


if __name__ == "__main__":
    main()
