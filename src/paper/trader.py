"""Paper trading кандидата B: 9 монет, равные веса, монета в кэше, если дневное закрытие ниже EMA50.
Ребаланс раз в 7 дней. Виртуальные деньги, никаких ключей и ордеров на бирже.

Состояние хранится в paper/state.json, журнал сделок в paper/trades.csv, капитал по дням в paper/equity.csv.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT", "DOGEUSDT"]
# Широкая вселенная (портфель B-43): исходные 9 + 34 монеты из H010 (непрерывная история на Binance с 2021)
WIDE_EXTRA = ("LTC BCH DOT XLM TRX XTZ THETA VET UNI ATOM NEO AAVE IOTA SNX FIL ALGO YFI SUSHI COMP DASH ZEC EGLD KSM "
              "UMA ONT ZIL NEAR QTUM BAT HBAR RUNE ENJ CHZ MANA").split()
WIDE = SYMBOLS + [c + "USDT" for c in WIDE_EXTRA]
EMA_N, REBAL_D = 50, 7
COST_SIDE = 0.0015
START_CAPITAL = 10_000.0


def signals(dailies: dict[str, pd.DataFrame]) -> dict[str, bool]:
    """В рынке, если последнее ПОЛНОЕ дневное закрытие выше EMA50 (как в бэктесте: решение по закрытию D-1)."""
    out = {}
    for s, d in dailies.items():
        ema = d["close"].ewm(span=EMA_N, adjust=False, min_periods=EMA_N).mean()
        out[s] = bool(d["close"].iat[-1] > ema.iat[-1])
    return out


def target_weights(sig: dict[str, bool]) -> dict[str, float]:
    n = len(sig)
    return {s: (1 / n if v else 0.0) for s, v in sig.items()}


def new_state(today: str, symbols: list[str] = SYMBOLS) -> dict:
    return {"start": today, "last_run": None, "last_rebalance": None, "cash": START_CAPITAL,
            "units": {s: 0.0 for s in symbols}}


def portfolio_value(state: dict, prices: dict[str, float]) -> float:
    return state["cash"] + sum(u * prices[s] for s, u in state["units"].items())


def rebalance(state: dict, weights: dict[str, float], prices: dict[str, float], when: str) -> list[dict]:
    """Довести позиции до целевых весов по текущим ценам, комиссия с оборота."""
    value = portfolio_value(state, prices)
    trades = []
    for s in weights:
        cur = state["units"][s] * prices[s]
        tgt = weights[s] * value
        delta = tgt - cur
        if abs(delta) < 1e-6 * value:
            continue
        fee = abs(delta) * COST_SIDE
        state["units"][s] += delta / prices[s]
        state["cash"] -= delta + fee
        trades.append({"time": when, "symbol": s, "side": "BUY" if delta > 0 else "SELL",
                       "usdt": round(abs(delta), 2), "price": prices[s], "fee": round(fee, 4)})
    state["last_rebalance"] = when[:10]
    return trades


def due(state: dict, today: str) -> bool:
    if state["last_rebalance"] is None:
        return True
    days = (pd.Timestamp(today) - pd.Timestamp(state["last_rebalance"])).days
    return days >= REBAL_D


def step(state: dict, dailies: dict, prices: dict, now: datetime) -> tuple[dict, list, dict]:
    """Один ежедневный шаг. Идемпотентен: второй запуск в тот же день UTC ничего не меняет."""
    today, when = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d %H:%M UTC")
    if state["last_run"] == today:
        return state, [], {}
    sig = signals(dailies)
    trades = rebalance(state, target_weights(sig), prices, when) if due(state, today) else []
    state["last_run"] = today
    value = portfolio_value(state, prices)
    row = {"date": today, "value": round(value, 2), "cash_share": round(state["cash"] / value, 3),
           "in_market": sum(sig.values()), "rebalanced": bool(trades) or state["last_rebalance"] == today}
    return state, trades, row


def load_state(dirp: Path, today: str, symbols: list[str] = SYMBOLS) -> dict:
    p = dirp / "state.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else new_state(today, symbols)


def save(dirp: Path, state: dict, trades: list, row: dict):
    dirp.mkdir(exist_ok=True)
    (dirp / "state.json").write_text(json.dumps(state, indent=1), encoding="utf-8")
    if trades:
        t = dirp / "trades.csv"
        pd.DataFrame(trades).to_csv(t, mode="a", header=not t.exists(), index=False)
    if row:
        e = dirp / "equity.csv"
        pd.DataFrame([row]).to_csv(e, mode="a", header=not e.exists(), index=False)
