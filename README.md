# Анализатор крипты: исследовательский конвейер

Система проверяет торговые гипотезы на исторических данных честно: заранее записанный критерий,
разделение train/valid/test, издержки с первого дня, тесты против заглядывания в будущее.
Это не торговый бот и не гарантия прибыли.

## Запуск (PowerShell, из папки проекта)
```
.venv\Scripts\python -m pytest -q          # тесты
.venv\Scripts\python scripts\run_all.py    # докачать данные и прогнать H001
```
Отчёт: `reports/H001.html`, качество данных: `reports/data_quality.json`.
Параметры: `config.yaml`. Журнал гипотез: `HYPOTHESES.md`.

## Данные (публичные API, без ключей)
- Binance spot свечи 1h, Binance USDT-M funding, Bybit linear open interest 1h. BTC, ETH, SOL, с 2021 года.

## Структура
- `src/data`: загрузка, хранение (Parquet), контроль качества
- `src/features`: признаки перекоса позиций
- `src/events`: детектор событий
- `src/research`: event study и отчёт

## Paper trading (кандидат B: тренд EMA50, 9 монет)
Виртуальные 10 000 USDT, без ключей и реальных ордеров. Запуск раз в день после 03:05 МСК (00:05 UTC):
```
.venv\Scripts\python scripts\paper_trade.py    # шаг дня (повторный запуск безопасен)
.venv\Scripts\python scripts\paper_check.py    # сверка с бэктестом, норма: расхождение < 2%
```
Файлы: `paper/state.json`, `paper/trades.csv`, `paper/equity.csv`.
Правило остановки (заранее): если через 3 месяца расхождение с бэктестом > 2% или найдена ошибка — стоп и разбор.
Реальные деньги — не раньше 3 месяцев paper trading и только минимальные суммы.

## Дашборд
`dashboard.html` в корне проекта: открыть двойным кликом. Пересобирается автоматически после ежедневного запуска
(задание Планировщика `CryptoPaperTrading`, 17:15 по времени компьютера). Вручную:
```
.venv\Scripts\python scripts\build_dashboard.py
```
