# Архив данных

Эта ветка хранит данные, которые копятся автоматически (код — в ветке `main`).

- `derivs/hyperliquid_YYYY-MM.csv` — ежечасный снимок Hyperliquid по 9 монетам: funding (за час), open interest
  (в монетах), mark/oracle цена, премия, суточный оборот. Время: `hour_utc` — час снимка, `fetched_at` — момент получения.
- `notify_state.json` — служебное состояние уведомлений.
