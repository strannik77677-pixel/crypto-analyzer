"""Загрузка публичных данных (ключи API не нужны). Докачка с последней сохранённой точки."""
import os
import time
import pandas as pd
import requests

from . import storage

HOUR_MS = 3_600_000
# В облаке (GitHub Actions, США) api.binance.com заблокирован: там задаётся зеркало data-api.binance.vision
SPOT_URL = os.environ.get("BINANCE_SPOT_URL", "https://api.binance.com")
SESSION = requests.Session()
SESSION.headers["User-Agent"] = "research-client"


def _get(url: str, params: dict, retries: int = 5):
    for i in range(retries):
        try:
            r = SESSION.get(url, params=params, timeout=20)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError):
            if i == retries - 1:
                raise
            time.sleep(2 ** i)


def _now_ms() -> int:
    return int(time.time() * 1000)


def _resume_from(dataset: str, symbol: str, start_ms: int, step_ms: int) -> int:
    old = storage.load(dataset, symbol)
    if old is None or old.empty:
        return start_ms
    return int(old["event_time"].max().value // 1_000_000) + step_ms


def fetch_klines(symbol: str, start_ms: int, end_ms: int | None = None) -> pd.DataFrame:
    """Binance spot, свечи 1h. event_time = время открытия свечи. Только закрытые свечи."""
    end_ms = end_ms or (_now_ms() // HOUR_MS) * HOUR_MS - HOUR_MS
    cur = _resume_from("klines_1h", symbol, start_ms, HOUR_MS)
    rows = []
    while cur <= end_ms:
        data = _get(f"{SPOT_URL}/api/v3/klines",
                    {"symbol": symbol, "interval": "1h", "startTime": cur, "endTime": end_ms, "limit": 1000})
        if not data:
            break
        rows += data
        cur = data[-1][0] + HOUR_MS
        time.sleep(0.15)
    if rows:
        df = pd.DataFrame(rows).iloc[:, :6]
        df.columns = ["event_time", "open", "high", "low", "close", "volume"]
        df["event_time"] = pd.to_datetime(df["event_time"], unit="ms", utc=True)
        cols = ["open", "high", "low", "close", "volume"]
        df[cols] = df[cols].astype(float)
        df["fetched_at"] = pd.Timestamp.now(tz="UTC")
        storage.append("klines_1h", symbol, df)
    return storage.load("klines_1h", symbol)


def fetch_funding(symbol: str, start_ms: int) -> pd.DataFrame:
    """Binance USDT-M funding. event_time = момент расчёта ставки (тогда она и становится известна)."""
    cur = _resume_from("funding", symbol, start_ms, 1)
    rows = []
    while True:
        data = _get("https://fapi.binance.com/fapi/v1/fundingRate",
                    {"symbol": symbol, "startTime": cur, "limit": 1000})
        if not data:
            break
        rows += data
        if len(data) < 1000:
            break
        cur = data[-1]["fundingTime"] + 1
        time.sleep(0.3)
    if rows:
        df = pd.DataFrame(rows)
        df["event_time"] = pd.to_datetime(df["fundingTime"], unit="ms", utc=True)
        df["funding"] = df["fundingRate"].astype(float)
        df = df[["event_time", "funding"]].copy()
        df["fetched_at"] = pd.Timestamp.now(tz="UTC")
        storage.append("funding", symbol, df)
    return storage.load("funding", symbol)


def fetch_open_interest(symbol: str, start_ms: int) -> pd.DataFrame:
    """Bybit linear OI, 1h (у Binance публичная история OI только ~30 дней)."""
    end_all = _now_ms()
    cur = _resume_from("oi_1h", symbol, start_ms, HOUR_MS)
    rows = []
    while cur < end_all:
        end = min(cur + 199 * HOUR_MS, end_all)
        data = _get("https://api.bybit.com/v5/market/open-interest",
                    {"category": "linear", "symbol": symbol, "intervalTime": "1h",
                     "startTime": cur, "endTime": end, "limit": 200})
        if data.get("retCode") != 0:
            raise RuntimeError(f"Bybit: {data.get('retMsg')}")
        rows += data["result"]["list"]
        cur = end + HOUR_MS
        time.sleep(0.12)
    if rows:
        df = pd.DataFrame(rows)
        df["event_time"] = pd.to_datetime(df["timestamp"].astype("int64"), unit="ms", utc=True)
        df["oi"] = df["openInterest"].astype(float)
        df = df[["event_time", "oi"]].copy()
        df["fetched_at"] = pd.Timestamp.now(tz="UTC")
        storage.append("oi_1h", symbol, df)
    return storage.load("oi_1h", symbol)


def fetch_daily(symbol: str, limit: int = 400) -> pd.DataFrame:
    """Дневные свечи Binance spot (без сохранения): индекс — время открытия дня UTC. Последняя (текущая) свеча не закрыта."""
    data = _get(f"{SPOT_URL}/api/v3/klines", {"symbol": symbol, "interval": "1d", "limit": limit})
    df = pd.DataFrame(data).iloc[:, :6]
    df.columns = ["event_time", "open", "high", "low", "close", "volume"]
    df["event_time"] = pd.to_datetime(df["event_time"], unit="ms", utc=True)
    return df.set_index("event_time").astype(float)


def all_prices() -> dict[str, float]:
    """Текущие цены всех пар одним запросом."""
    return {x["symbol"]: float(x["price"]) for x in _get(f"{SPOT_URL}/api/v3/ticker/price", {})}
