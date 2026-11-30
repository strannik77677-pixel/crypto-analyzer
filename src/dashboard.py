"""Дашборд: одна HTML-страница с вкладками «Обзор», «Радар», «Исследования».
Данные считаются здесь и встраиваются как JSON; оформление и графики — в src/ui (style.css, app.js, body.html, icons.svg)."""
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from src import radar
from src.data import storage
from src.paper import trader
from src.paper.reconcile import load_dailies, compare, backtest_b

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"
E = html.escape


# ---------- данные ----------

def last_run() -> dict:
    log = PAPER / "run.log"
    if not log.exists():
        return {"when": None, "ok": None, "text": "Автозапуск ещё не выполнялся"}
    blocks = log.read_text(encoding="utf-8", errors="replace").split("=====")
    head, body = (blocks[-2].strip(), blocks[-1].strip()) if len(blocks) >= 3 else ("", "")
    m = re.search(r"exit code: (\S+)", body)
    ok = m is not None and m.group(1) == "0"
    utc = re.search(r"/ (.+ UTC)", head)
    return {"when": utc.group(1) if utc else head, "ok": ok,
            "text": body.replace(m.group(0), "").strip() if m else body}


def hypotheses() -> list[dict]:
    p = ROOT / "HYPOTHESES.md"
    if not p.exists():
        return []
    out = []
    for sec in re.split(r"\n## ", p.read_text(encoding="utf-8"))[1:]:
        title = sec.splitlines()[0].strip()
        st = re.search(r"^\*\*Статус[^\n]*", sec, re.M)
        s = re.sub(r"\*\*|Статус\s*H\d+\s*:?", "", st.group(0)).strip(" :") if st else "в работе"
        s = s.split(". ")[0]
        kind = "open" if not st else ("pass" if re.search(r"прош[её]л", s) and not re.search(r"\bнет\b", s.split(",")[0]) else "fail")
        rid = title.split(" ")[0]
        out.append({"id": rid, "title": title.split("—", 1)[-1].strip(), "status": s.strip(" ."), "kind": kind})
    return out


def _series(s: pd.Series, digits=2) -> list:
    s = s.dropna()
    return [[pd.Timestamp(i).strftime("%Y-%m-%d"), round(float(v), digits)] for i, v in s.items()]


def wide_portfolio() -> dict | None:
    """Портфель B-43: состояние, капитал по дням, какие монеты сейчас выше EMA50 (по закрытым дням)."""
    d = ROOT / "paper_wide"
    if not (d / "state.json").exists():
        return None
    st = json.loads((d / "state.json").read_text(encoding="utf-8"))
    eq = pd.read_csv(d / "equity.csv", parse_dates=["date"]) if (d / "equity.csv").exists() else pd.DataFrame()
    value = float(eq["value"].iat[-1]) if len(eq) else trader.START_CAPITAL
    coins = []
    if (d / "closes.csv").exists():
        c = pd.read_csv(d / "closes.csv", index_col=0, parse_dates=True)
        ema = c.ewm(span=trader.EMA_N, adjust=False, min_periods=trader.EMA_N).mean()
        dist = (c.iloc[-1] / ema.iloc[-1] - 1).dropna().sort_values(ascending=False)
        coins = [{"coin": k, "dist50": float(v), "in": bool(v > 0)} for k, v in dist.items()]
    return {"value": value, "chg": value / trader.START_CAPITAL - 1, "start": st["start"],
            "cash": st["cash"] / value if value else 1.0, "n": len(st["units"]),
            "in": sum(1 for x in coins if x["in"]), "coins": coins, "days": len(eq),
            "next_reb": (pd.Timestamp(st["last_rebalance"]) + pd.Timedelta(days=trader.REBAL_D)).strftime("%d.%m.%Y")
                        if st.get("last_rebalance") else "—",
            "equity": _series(eq.set_index("date")["value"]) if len(eq) else []}


def reversal_signal(dailies) -> dict:
    """Сигнал разворота: по 43 монетам, если есть их закрытия, иначе по 9."""
    p = ROOT / "paper_wide" / "closes.csv"
    if p.exists():
        c = pd.read_csv(p, index_col=0, parse_dates=True)
        b, n = radar.breadth_from_closes(c), c.shape[1]
    else:
        b, n = radar.history_breadth(dailies), len(dailies)
    r = radar.reversal(b)
    r["coins"] = n
    r["hist"] = _series(b.iloc[-90:] * 100, 0)
    return r


def collect() -> dict:
    now = datetime.now(timezone.utc)
    dailies = load_dailies()
    today = pd.Timestamp(now.date(), tz="UTC")
    dailies = {s: d[d.index < today] for s, d in dailies.items()}
    state = json.loads((PAPER / "state.json").read_text(encoding="utf-8")) if (PAPER / "state.json").exists() else None
    eq = pd.read_csv(PAPER / "equity.csv", parse_dates=["date"]) if (PAPER / "equity.csv").exists() else pd.DataFrame()
    trades = pd.read_csv(PAPER / "trades.csv") if (PAPER / "trades.csv").exists() else pd.DataFrame()

    table = radar.coin_table(dailies)
    # live-слой: последняя закрытая часовая свеча против EMA50 по вчерашнему закрытию (предварительно)
    live_t = None
    for i, r in table.iterrows():
        k = storage.load("klines_1h", r["symbol"])
        lc, lt = float(k["close"].iat[-1]), k["event_time"].iat[-1] + pd.Timedelta(hours=1)
        table.loc[i, "live"] = lc
        table.loc[i, "live_dist"] = lc / r["ema50"] - 1
        table.loc[i, "live_in"] = bool(lc > r["ema50"])
        live_t = lt if live_t is None else min(live_t, lt)
    reg = radar.regime(dailies, table)
    value = float(eq["value"].iat[-1]) if len(eq) else trader.START_CAPITAL
    cmp_rows, worst = [], None
    if len(eq) >= 2:
        cmp = compare(eq, dailies)
        if len(cmp):
            worst = float(cmp["diff_pct"].abs().max())
            cmp_rows = {"paper": _series(cmp.set_index("date")["value"]), "bt": _series(cmp.set_index("date")["backtest"])}
    elif len(eq):
        cmp_rows = {"paper": _series(eq.set_index("date")["value"]), "bt": []}

    ctx_start = pd.Timestamp("2026-01-01", tz="UTC")
    b = backtest_b(dailies, ctx_start)
    base = backtest_b(dailies, ctx_start, with_trend=False)

    btc = dailies["BTCUSDT"]["close"]
    btc_y = btc.iloc[-365:]
    lags = [(now - d.index[-1].to_pydatetime()).total_seconds() / 3600 - 24 for d in dailies.values()]

    return {
        "updated": now.strftime("%d.%m.%Y %H:%M"),
        "live_time": live_t.strftime("%d.%m %H:%M") if live_t is not None else None,
        "run": last_run(),
        "kpi": {
            "value": value, "chg": value / trader.START_CAPITAL - 1,
            "in": int(table["in"].sum()), "n": len(table),
            "cash": (state["cash"] / value) if state else 1.0,
            "next_reb": (pd.Timestamp(state["last_rebalance"]) + pd.Timedelta(days=trader.REBAL_D)).strftime("%d.%m.%Y")
                        if state and state.get("last_rebalance") else "—",
            "start": state["start"] if state else None, "days": len(eq),
            "worst_diff": worst,
        },
        "equity": cmp_rows,
        "ctx": {"b": _series((b / b.iloc[0] - 1) * 100, 1), "base": _series((base / base.iloc[0] - 1) * 100, 1)},
        "regime": {k: (None if v is None else (float(v) if isinstance(v, (float, np.floating)) else v)) for k, v in reg.items()},
        "breadth": _series(radar.history_breadth(dailies) * 100, 0),
        "btc": {"close": _series(btc_y, 0),
                "ema50": _series(radar._ema(btc, 50).iloc[-365:], 0),
                "ema200": _series(radar._ema(btc, 200).iloc[-365:], 0)},
        "coins": json.loads(table.drop(columns=["symbol"]).to_json(orient="records")),
        "deriv": radar.derivatives(),
        "trades": trades.tail(20).iloc[::-1].to_dict(orient="records") if len(trades) else [],
        "hyps": hypotheses(),
        "data_lag_h": max(0.0, max(lags)),
        "hist": {s[:-4]: {"close": _series(d["close"].iloc[-365:], 6),
                          "ema50": _series(radar._ema(d["close"], 50).iloc[-365:], 6),
                          "ema200": _series(radar._ema(d["close"], 200).iloc[-365:], 6)} for s, d in dailies.items()},
        "wide": wide_portfolio(),
        "reversal": reversal_signal(dailies),
        "h010": json.loads((ROOT / "reports" / "H010_summary.json").read_text(encoding="utf-8"))
                if (ROOT / "reports" / "H010_summary.json").exists() else None,
    }


# ---------- страница ----------

UI = Path(__file__).resolve().parent / "ui"
FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
         '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;600'
         '&family=Space+Grotesk:wght@500;600&display=swap">')


def build() -> Path:
    data = collect()
    payload = json.dumps(data, ensure_ascii=False, default=lambda o: None if isinstance(o, float) and np.isnan(o) else str(o))
    payload = payload.replace("NaN", "null").replace("</", "<\\/")
    read = lambda n: (UI / n).read_text(encoding="utf-8")
    head = ('<title>Анализатор крипты</title><meta name="claude:viewport-fit-sides" content="cover">'
            '<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 24 24%22 fill=%22none%22 '
            'stroke=%22%230b8fb3%22 stroke-width=%222%22%3E%3Ccircle cx=%2212%22 cy=%2212%22 r=%229%22/%3E%3Ccircle cx=%2212%22 cy=%2212%22 r=%224.5%22/%3E%3C/svg%3E">')
    content = (f'{FONTS}<style>{read("style.css")}</style>{read("icons.svg")}'
               f'{read("body.html").replace("{updated}", E(data["updated"]))}'
               f'<script type="application/json" id="data">{payload}</script><script>{read("app.js")}</script>')
    page = (f'<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">{head}</head>'
            f'<body>{content}</body></html>')
    out = ROOT / "dashboard.html"
    out.write_text(page, encoding="utf-8")
    (ROOT / "publish").mkdir(exist_ok=True)
    (ROOT / "publish" / "dashboard.html").write_text(f"{head}{content}", encoding="utf-8")
    return out
