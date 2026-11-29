"""Скачать/докачать все данные и проверить качество."""
import sys, json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pandas as pd, yaml
from src.data import exchanges, quality


def main():
    cfg = yaml.safe_load(open(ROOT / "config.yaml", encoding="utf-8"))
    start_ms = int(pd.Timestamp(cfg["start"], tz="UTC").value // 1_000_000)
    reports = []
    for s in cfg["symbols"]:
        print(f"[{s}] свечи...", flush=True); k = exchanges.fetch_klines(s, start_ms)
        print(f"[{s}] funding...", flush=True); f = exchanges.fetch_funding(s, start_ms)
        print(f"[{s}] OI...", flush=True); o = exchanges.fetch_open_interest(s, start_ms)
        reports += [
            quality.check(k, "1h", f"klines_1h {s}", ["open", "high", "low", "close", "volume"], jump_limit=0.25),
            quality.check(o, "1h", f"oi_1h {s}", ["oi"], max_gap_share=0.02),
            # funding: Binance иногда меняет интервал, поэтому проверка дыр мягкая; знак может быть любым
            quality.check(f, "8h", f"funding {s}", ["funding"], max_gap_share=0.2, positive=False),
        ]
    for r in reports:
        print(("OK  " if r["ok"] else "BAD ") + json.dumps(r, ensure_ascii=False))
    (ROOT / "reports").mkdir(exist_ok=True)
    json.dump(reports, open(ROOT / "reports" / "data_quality.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return reports


if __name__ == "__main__":
    main()
