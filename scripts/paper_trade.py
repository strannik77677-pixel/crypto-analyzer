"""Шаг paper trading для обоих портфелей стратегии B. Безопасно запускать повторно (раз в сутки по UTC).
  B-9  (paper/):      9 монет, исходный портфель.
  B-43 (paper_wide/): 43 монеты, расширенная вселенная из H010. Дневные свечи берутся напрямую с биржи.
python scripts/paper_trade.py"""
import sys
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pandas as pd
from src.data import exchanges
from src.research.trend_filter import daily
from src.paper import trader


def report(name, state, trades, row, sig):
    if not row:
        print(f"[{name}] Сегодня уже запускалось, ничего не делаю.")
        return
    print(f"[{name}] {row['date']}: капитал {row['value']:.2f} USDT, в рынке {row['in_market']}/{len(sig)}, кэш {row['cash_share']:.0%}")
    for t in trades:
        print(f"  {t['side']} {t['symbol']} {t['usdt']} USDT @ {t['price']}")
    if not trades and state["last_rebalance"] == row["date"]:
        print("  Ребаланс сегодня: сделок нет, позиции уже соответствуют сигналам.")
    elif not trades:
        print(f"  Ребаланс не сегодня (последний {state['last_rebalance']}, раз в 7 дней).")


def main():
    now = datetime.now(timezone.utc)
    today = pd.Timestamp(now.date(), tz="UTC")

    # B-9: часовые свечи (нужны и для live-слоя дашборда)
    start_ms = int(pd.Timestamp("2025-01-01", tz="UTC").value // 1_000_000)  # год+ истории: EMA200 и метрики радара
    d9 = {}
    for s in trader.SYMBOLS:
        k = exchanges.fetch_klines(s, start_ms)
        d9[s] = daily(k.set_index("event_time")).loc[lambda d: d.index < today]
    st = trader.load_state(ROOT / "paper", now.strftime("%Y-%m-%d"), trader.SYMBOLS)
    st, tr, row = trader.step(st, d9, {s: float(exchanges._get(f"{exchanges.SPOT_URL}/api/v3/ticker/price", {"symbol": s})["price"]) for s in trader.SYMBOLS}, now)
    trader.save(ROOT / "paper", st, tr, row)
    report("B-9", st, tr, row, d9)

    # B-43: дневные свечи напрямую, только закрытые дни
    # сбой широкого портфеля не должен ломать основной B-9
    try:
        prices_all = exchanges.all_prices()
        d43 = {}
        for s in trader.WIDE:
            d = exchanges.fetch_daily(s, 200)
            d43[s] = d[d.index < today]
        st = trader.load_state(ROOT / "paper_wide", now.strftime("%Y-%m-%d"), trader.WIDE)
        st, tr, row = trader.step(st, d43, {s: prices_all[s] for s in trader.WIDE}, now)
        trader.save(ROOT / "paper_wide", st, tr, row)
        report("B-43", st, tr, row, d43)
        d43_close = pd.DataFrame({s[:-4]: d["close"] for s, d in d43.items()})
        d43_close.to_csv(ROOT / "paper_wide" / "closes.csv")   # для сверки и дашборда (последние 200 дней)
    except Exception as e:
        print(f"[B-43] ОШИБКА: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
