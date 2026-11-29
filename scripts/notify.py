"""Уведомления в Telegram. Без секретов TELEGRAM_BOT_TOKEN и TELEGRAM_CHAT_ID только печатает, что отправил бы.

python scripts/notify.py <папка_архива> [статус_шага_paper]
События (каждое отправляется один раз): сделки за сегодня, сбой шага paper trading, пересечение EMA50 внутри дня,
смена режима рынка, расхождение с бэктестом > 2%, недельная сводка (понедельник)."""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pandas as pd
import requests

from src.dashboard import collect

PAGE = "https://strannik77677-pixel.github.io/crypto-analyzer/"


def send(text: str) -> bool:
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("[telegram не настроен] " + text.replace("\n", " | "))
        return False
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}, timeout=15)
    if not r.ok:
        print("Telegram ответил ошибкой:", r.status_code, r.text[:200])
    return r.ok


def pct(x, d=1):
    return "—" if x is None else f"{x * 100:+.{d}f}%"


def messages(D: dict, state: dict, today: str, step_status: str, trades_today: list[dict], weekday: int) -> tuple[list[str], dict]:
    out, new = [], dict(state)
    sent = set(state.get("sent", []))

    def once(key, text):
        if key not in sent:
            out.append(text); sent.add(key)

    if step_status not in ("success", ""):
        once(f"fail:{today}", f"⚠️ <b>Сбой paper trading</b> ({today}). Шаг завершился со статусом «{step_status}». Проверь Actions.")
    if trades_today:
        lines = [f"{'🟢 Покупка' if t['side'] == 'BUY' else '🔴 Продажа'} {t['symbol'].replace('USDT', '')}: {t['usdt']:,.0f} USDT по {t['price']:g}"
                 for t in trades_today]
        once(f"trades:{today}", "<b>Ребаланс стратегии B</b>\n" + "\n".join(lines) +
             f"\nКапитал: {D['kpi']['value']:,.0f} USDT ({pct(D['kpi']['chg'], 2)})")
    for c in D["coins"]:
        if c.get("live_in") is not None and c["live_in"] != c["in"]:
            word = "поднялась выше" if c["live_in"] else "опустилась ниже"
            once(f"cross:{today}:{c['coin']}",
                 f"👀 <b>{c['coin']}</b> {word} EMA50 внутри дня ({pct(c['live_dist'])}). Предварительно: решение по закрытию дня.")
    reg = D["regime"]["name"]
    if state.get("regime") and state["regime"] != reg:
        once(f"regime:{today}:{reg}", f"🧭 <b>Режим рынка сменился</b>: {state['regime']} → {reg}. {D['regime']['text']}")
    new["regime"] = reg
    w = D["kpi"].get("worst_diff")
    if w is not None and w >= 2:
        once(f"diff:{today}", f"⚠️ <b>Расхождение paper trading с бэктестом {w:.2f}%</b> (норма &lt; 2%). По правилу — стоп и разбор.")
    if weekday == 0:
        k = D["kpi"]
        once(f"weekly:{today}",
             f"📊 <b>Неделя</b>\nКапитал: {k['value']:,.0f} USDT ({pct(k['chg'], 2)}), в рынке {k['in']}/{k['n']}\n"
             f"Режим: {reg}, монет выше EMA50: {D['regime']['breadth'] * 100:.0f}%\n"
             f"Расхождение с бэктестом: {'—' if w is None else f'{w:.2f}%'}\nСледующий ребаланс: {k['next_reb']}\n{PAGE}")
    new["sent"] = sorted(sent)[-300:]
    return out, new


def main():
    store = Path(sys.argv[1] if len(sys.argv) > 1 else "store")
    step_status = sys.argv[2] if len(sys.argv) > 2 else ""
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    sp = store / "notify_state.json"
    state = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    tp = ROOT / "paper" / "trades.csv"
    trades = pd.read_csv(tp) if tp.exists() else pd.DataFrame(columns=["time"])
    trades_today = trades[trades["time"].astype(str).str.startswith(today)].to_dict(orient="records")
    D = collect()
    msgs, new = messages(D, state, today, step_status, trades_today, now.weekday())
    delivered = all(send(m) for m in msgs) if msgs else True
    configured = bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))
    if delivered or not configured:   # без настроенного бота состояние тоже сохраняем, чтобы не слать старое потом
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Сообщений: {len(msgs)}")


if __name__ == "__main__":
    main()
