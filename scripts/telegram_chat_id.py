"""Узнать chat_id своего бота. Запуск: python scripts/telegram_chat_id.py
Токен вводится скрыто и никуда не сохраняется. Перед запуском напиши боту /start в Telegram."""
import getpass
import requests

token = getpass.getpass("Токен бота от @BotFather (ввод скрыт): ").strip()
r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=15).json()
if not r.get("ok"):
    raise SystemExit(f"Telegram не принял токен: {r.get('description')}")
chats = {u["message"]["chat"]["id"]: u["message"]["chat"].get("first_name", "") for u in r["result"] if "message" in u}
if not chats:
    raise SystemExit("Сообщений нет. Напиши боту /start в Telegram и запусти скрипт ещё раз.")
for cid, name in chats.items():
    print(f"chat_id: {cid}  ({name})")
    requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                  json={"chat_id": cid, "text": "Бот анализатора крипты подключён ✅"}, timeout=15)
print("Тестовое сообщение отправлено. Этот chat_id сохрани в секрет TELEGRAM_CHAT_ID.")
