"""Запускать раз в день после 00:05 UTC (03:05 МСК). Безопасно запускать повторно.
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

PAPER = ROOT / "paper"


def main():
    now = datetime.now(timezone.utc)
    start_ms = int(pd.Timestamp("2025-01-01", tz="UTC").value // 1_000_000)  # год+ истории: EMA200 и годовые метрики радара; докачка инкрементальная
    dailies, prices = {}, {}
    for s in trader.SYMBOLS:
        k = exchanges.fetch_klines(s, start_ms)
        d = daily(k.set_index("event_time"))
        d = d[d.index < pd.Timestamp(now.date(), tz="UTC")]  # только полностью закрытые дни
        dailies[s] = d
        prices[s] = float(exchanges._get(f"{exchanges.SPOT_URL}/api/v3/ticker/price", {"symbol": s})["price"])
    state = trader.load_state(PAPER, now.strftime("%Y-%m-%d"))
    state, trades, row = trader.step(state, dailies, prices, now)
    trader.save(PAPER, state, trades, row)
    if not row:
        print("Сегодня уже запускалось, ничего не делаю.")
        return
    sig = trader.signals(dailies)
    print(f"{row['date']}: капитал {row['value']:.2f} USDT, в рынке {row['in_market']}/9, кэш {row['cash_share']:.0%}")
    print("Сигналы:", " ".join(f"{s[:-4]}:{'+' if v else '-'}" for s, v in sig.items()))
    for t in trades:
        print(f"  {t['side']} {t['symbol']} {t['usdt']} USDT @ {t['price']}")
    if not trades and state["last_rebalance"] == row["date"]:
        print("  Ребаланс сегодня: сделок нет, позиции уже соответствуют сигналам.")
    elif not trades:
        print(f"  Ребаланс не сегодня (последний {state['last_rebalance']}, раз в 7 дней).")


if __name__ == "__main__":
    main()
