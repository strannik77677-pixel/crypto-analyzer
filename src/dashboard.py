"""Дашборд: одна HTML-страница (dashboard.html в корне проекта). Без внешних библиотек и интернета."""
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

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


def signal_rows(dailies: dict) -> list[dict]:
    today = pd.Timestamp(datetime.now(timezone.utc).date(), tz="UTC")
    rows = []
    for s, d in dailies.items():
        d = d[d.index < today]
        ema = d["close"].ewm(span=trader.EMA_N, adjust=False, min_periods=trader.EMA_N).mean()
        c, e = d["close"].iat[-1], ema.iat[-1]
        rows.append({"coin": s[:-4], "close": c, "ema": e, "dist": c / e - 1, "in": c > e, "day": d.index[-1]})
    return rows


def hypotheses() -> list[dict]:
    p = ROOT / "HYPOTHESES.md"
    if not p.exists():
        return []
    txt = p.read_text(encoding="utf-8")
    out = []
    for sec in re.split(r"\n## ", txt)[1:]:
        title = sec.splitlines()[0].strip()
        st = re.search(r"^\*\*Статус[^\n]*", sec, re.M)
        s = re.sub(r"\*\*|Статус\s*H\d+\s*:?", "", st.group(0)).strip(" :") if st else "в работе"
        s = s.split(". ")[0]
        kind = "open" if not st else ("pass" if re.search(r"прош[её]л", s) and "нет" not in s.split(",")[0] else "fail")
        rid = title.split(" ")[0]
        rep = next((f"reports/{n}" for n in [f"{rid}.html", f"{rid}_test.html"] if (ROOT / "reports" / n).exists()), None)
        out.append({"id": rid, "title": title.split("—", 1)[-1].strip(), "status": s.strip(" ."), "kind": kind, "report": rep})
    return out


# ---------- графики (inline SVG) ----------

def svg_lines(series: list[tuple[str, pd.Series, str]], height=220, pct=False) -> str:
    series = [(n, s.dropna(), c) for n, s, c in series if s is not None and len(s.dropna()) >= 2]
    if not series:
        return '<p class="muted">График появится, когда накопится минимум 2 дня.</p>'
    W, H, L, R, T, B = 760, height, 56, 12, 12, 26
    xs = sorted(set().union(*[set(s.index) for _, s, _ in series]))
    x0, x1 = xs[0], xs[-1]
    lo = min(s.min() for _, s, _ in series); hi = max(s.max() for _, s, _ in series)
    pad = (hi - lo) * 0.08 or abs(hi) * 0.02 or 1
    lo, hi = lo - pad, hi + pad
    fx = lambda x: L + (W - L - R) * ((x - x0) / (x1 - x0) if x1 != x0 else 0.5)
    fy = lambda y: T + (H - T - B) * (1 - (y - lo) / (hi - lo))
    g = []
    for k in range(5):
        y = lo + (hi - lo) * k / 4
        lab = f"{y:+.0f}%" if pct else f"{y:,.0f}".replace(",", " ")
        g.append(f'<line x1="{L}" x2="{W-R}" y1="{fy(y):.1f}" y2="{fy(y):.1f}" class="grid"/>'
                 f'<text x="{L-6}" y="{fy(y)+4:.1f}" class="ax" text-anchor="end">{lab}</text>')
    for x in [x0, x0 + (x1 - x0) / 2, x1]:
        g.append(f'<text x="{fx(x):.1f}" y="{H-6}" class="ax" text-anchor="middle">{pd.Timestamp(x):%d.%m.%y}</text>')
    paths, legend = [], []
    for name, s, color in series:
        pts = " ".join(f"{fx(x):.1f},{fy(v):.1f}" for x, v in s.items())
        paths.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round"/>')
        last = s.iloc[-1]
        legend.append(f'<span><i style="background:{color}"></i>{E(name)}: <b>{f"{last:+.1f}%" if pct else f"{last:,.0f}".replace(",", " ")}</b></span>')
    return (f'<div class="legend">{"".join(legend)}</div>'
            f'<svg viewBox="0 0 {W} {H}" role="img" preserveAspectRatio="none">{"".join(g)}{"".join(paths)}</svg>')


# ---------- страница ----------

CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#1b1f24;--muted:#667085;--line:#e4e7ec;--good:#1a7f37;--bad:#cf222e;--warn:#9a6700;--accent:#2563eb;--gray:#98a2b3}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#0f1115;--card:#171a21;--ink:#e6e8eb;--muted:#98a2b3;--line:#2a2f3a;--good:#3fb950;--bad:#f85149;--warn:#d29922;--accent:#58a6ff;--gray:#6e7681;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#0f1115;--card:#171a21;--ink:#e6e8eb;--muted:#98a2b3;--line:#2a2f3a;--good:#3fb950;--bad:#f85149;--warn:#d29922;--accent:#58a6ff;--gray:#6e7681;color-scheme:dark}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:980px;margin:auto;padding-block:16px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
h1{font-size:20px;margin:4px 0 2px}h2{font-size:15px;margin:0 0 10px;color:var(--muted);font-weight:600;text-transform:uppercase;letter-spacing:.04em}
.sub{color:var(--muted);font-size:13px;margin-bottom:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin-bottom:12px}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px}
.kpi .l{color:var(--muted);font-size:12px}.kpi .v{font-size:22px;font-weight:650;font-variant-numeric:tabular-nums}.kpi .s{font-size:12px;color:var(--muted)}
@media (max-width:640px){.kpis{grid-template-columns:repeat(2,1fr)}.kpi .v{font-size:19px}}
.banner{display:flex;gap:10px;align-items:flex-start;border-radius:12px;padding:12px 14px;margin-bottom:12px;border:1px solid var(--line);background:var(--card)}
.dot{width:10px;height:10px;border-radius:50%;margin-top:6px;flex:none}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{padding:7px 6px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th{color:var(--muted);font-weight:500;font-size:12px}td:first-child,th:first-child{text-align:left}
.scroll{overflow-x:auto}
.pill{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;font-weight:600}
.in{background:color-mix(in srgb,var(--good) 15%,transparent);color:var(--good)}.out{background:color-mix(in srgb,var(--gray) 18%,transparent);color:var(--muted)}
.pass{color:var(--good)}.fail{color:var(--bad)}.open{color:var(--warn)}
.bar{position:relative;height:6px;background:var(--line);border-radius:3px;min-width:80px}.bar b{position:absolute;top:0;height:6px;border-radius:3px}
.bar .mid{position:absolute;left:50%;top:-3px;width:1px;height:12px;background:var(--muted)}
svg{width:100%;height:auto;display:block}.grid{stroke:var(--line)}.ax{fill:var(--muted);font-size:11px}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:13px;margin-bottom:6px}.legend i{display:inline-block;width:10px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
.muted{color:var(--muted)}a{color:var(--accent)}
.note{font-size:12px;color:var(--muted);margin-top:8px}
"""


def fmt_price(x):
    if x >= 1000:
        return f"{x:,.0f}".replace(",", " ")
    if x >= 1:
        return f"{x:,.2f}"
    return f"{x:.4f}"


def fmt_money(x):
    return f"{x:,.0f}".replace(",", " ")


def build() -> Path:
    now = datetime.now(timezone.utc)
    dailies = load_dailies()
    state_p = PAPER / "state.json"
    state = json.loads(state_p.read_text(encoding="utf-8")) if state_p.exists() else None
    eq = pd.read_csv(PAPER / "equity.csv", parse_dates=["date"]) if (PAPER / "equity.csv").exists() else pd.DataFrame()
    trades = pd.read_csv(PAPER / "trades.csv") if (PAPER / "trades.csv").exists() else pd.DataFrame()
    run = last_run()
    sigs = signal_rows(dailies)
    hyps = hypotheses()

    # KPI
    value = eq["value"].iat[-1] if len(eq) else trader.START_CAPITAL
    chg = value / trader.START_CAPITAL - 1
    n_in = sum(r["in"] for r in sigs)
    next_reb = (pd.Timestamp(state["last_rebalance"]) + pd.Timedelta(days=trader.REBAL_D)).strftime("%d.%m.%Y") if state and state.get("last_rebalance") else "—"
    days = len(eq)
    diff_txt, diff_cls = "нужно ≥ 2 дня", "muted"
    cmp = None
    if len(eq) >= 2:
        cmp = compare(eq, dailies)
        if len(cmp):
            w = cmp["diff_pct"].abs().max()
            diff_txt, diff_cls = f"{w:.2f}%", ("pass" if w < 2 else "fail")

    # баннер статуса
    stale = run["when"] is None
    if run["ok"] is False:
        color, head = "var(--bad)", "Последний запуск завершился с ошибкой"
    elif stale:
        color, head = "var(--warn)", "Автозапуск ещё не выполнялся"
    else:
        color, head = "var(--good)", "Система работает"
    banner = (f'<div class="banner"><span class="dot" style="background:{color}"></span><div><b>{head}</b>'
              f'<div class="muted" style="font-size:13px">Последний запуск: {E(run["when"] or "—")}. '
              f'{E(run["text"].splitlines()[0] if run["text"] else "")}</div></div></div>')

    kpis = f"""<div class="kpis">
<div class="kpi"><div class="l">Виртуальный капитал</div><div class="v">{fmt_money(value)}</div><div class="s">USDT · {chg:+.2%} с начала</div></div>
<div class="kpi"><div class="l">В рынке</div><div class="v">{n_in} / {len(sigs)}</div><div class="s">кэш {(state['cash']/value if state else 1):.0%}</div></div>
<div class="kpi"><div class="l">Следующий ребаланс</div><div class="v">{next_reb}</div><div class="s">раз в {trader.REBAL_D} дней</div></div>
<div class="kpi"><div class="l">Расхождение с бэктестом</div><div class="v {diff_cls}">{diff_txt}</div><div class="s">день {days} из ~90 · норма &lt; 2%</div></div>
</div>"""

    # сигналы
    srows = []
    for r in sorted(sigs, key=lambda r: -r["dist"]):
        d = max(-0.3, min(0.3, r["dist"]))
        left, width = (50, d / 0.3 * 50) if d >= 0 else (50 + d / 0.3 * 50, -d / 0.3 * 50)
        col = "var(--good)" if r["in"] else "var(--gray)"
        srows.append(f'<tr><td><b>{r["coin"]}</b></td><td>{fmt_price(r["close"])}</td><td>{fmt_price(r["ema"])}</td>'
                     f'<td>{r["dist"]:+.1%}</td><td><div class="bar"><span class="mid"></span><b style="left:{left:.1f}%;width:{width:.1f}%;background:{col}"></b></div></td>'
                     f'<td><span class="pill {"in" if r["in"] else "out"}">{"в рынке" if r["in"] else "кэш"}</span></td></tr>')
    sig_day = max(r["day"] for r in sigs).strftime("%d.%m.%Y")
    signals = (f'<div class="card"><h2>Сигналы на сегодня</h2><div class="scroll"><table><tr><th>Монета</th><th>Закрытие</th>'
               f'<th>EMA50</th><th>От EMA</th><th></th><th>Статус</th></tr>{"".join(srows)}</table></div>'
               f'<div class="note">По закрытию {sig_day} UTC. Монета в портфеле, если закрытие выше EMA50; веса меняются только в день ребаланса.</div></div>')

    # капитал
    if cmp is not None and len(cmp):
        paper_s = cmp.set_index("date")["value"]; bt_s = cmp.set_index("date")["backtest"]
    else:
        paper_s = eq.set_index("date")["value"] if len(eq) else None; bt_s = None
    eq_chart = svg_lines([("Paper trading", paper_s, "var(--accent)"), ("Бэктест за те же дни", bt_s, "var(--gray)")])

    # контекст: 2026
    ctx_start = pd.Timestamp("2026-01-01", tz="UTC")
    b = backtest_b(dailies, ctx_start); base = backtest_b(dailies, ctx_start, with_trend=False)
    ctx = svg_lines([("Стратегия B", (b / b.iloc[0] - 1) * 100, "var(--accent)"),
                     ("Равные веса, всегда в рынке", (base / base.iloc[0] - 1) * 100, "var(--gray)")], pct=True)

    # сделки
    if len(trades):
        t = trades.tail(20).iloc[::-1]
        trows = "".join(f'<tr><td>{E(str(x.time))}</td><td>{E(x.symbol[:-4])}</td><td class="{"pass" if x.side=="BUY" else "fail"}">{"Покупка" if x.side=="BUY" else "Продажа"}</td>'
                        f'<td>{fmt_money(x.usdt)}</td><td>{fmt_price(x.price)}</td><td>{x.fee:.2f}</td></tr>' for x in t.itertuples())
        trades_html = f'<div class="scroll"><table><tr><th>Время</th><th>Монета</th><th>Действие</th><th>USDT</th><th>Цена</th><th>Комиссия</th></tr>{trows}</table></div>'
    else:
        trades_html = '<p class="muted">Сделок пока нет: все монеты ниже EMA50, портфель в кэше. Это ожидаемое поведение правила.</p>'

    # гипотезы
    hrows = "".join(f'<tr><td><b>{E(h["id"])}</b></td><td style="text-align:left;white-space:normal">{E(h["title"])}</td>'
                    f'<td style="text-align:left;white-space:normal" class="{h["kind"]}">{E(h["status"])}</td>'
                    f'<td>{f"<a href=\"{h["report"]}\">отчёт</a>" if h["report"] else ""}</td></tr>' for h in hyps)

    # свежесть данных
    fresh = []
    for s in trader.SYMBOLS:
        k = pd.read_parquet(ROOT / "data" / "raw" / "klines_1h" / f"{s}.parquet", columns=["event_time"])
        lag = (now - k.event_time.max().to_pydatetime()).total_seconds() / 3600
        fresh.append(lag)
    worst_lag = max(fresh)

    content = f"""<main>
<h1>Анализатор крипты</h1>
<div class="sub">Paper trading · стратегия B: 9 монет, тренд-фильтр EMA50 · виртуальные деньги · обновлено {now:%d.%m.%Y %H:%M} UTC</div>
{banner}{kpis}
{signals}
<div class="card"><h2>Капитал paper trading</h2>{eq_chart}
<div class="note">Если линии расходятся больше чем на 2%, это повод искать ошибку исполнения или в модели.</div></div>
<div class="card"><h2>Как стратегия вела себя в 2026 (бэктест)</h2>{ctx}
<div class="note">Справочно: 2026 — медвежий год, на нём правило проходило финальный тест. В бычьем 2024–2025 оно отставало от рынка почти втрое.</div></div>
<div class="card"><h2>Последние сделки</h2>{trades_html}</div>
<div class="card"><h2>Гипотезы</h2><div class="scroll"><table><tr><th>ID</th><th style="text-align:left">Идея</th><th style="text-align:left">Итог</th><th></th></tr>{hrows}</table></div>
<div class="note">Полный журнал: <a href="HYPOTHESES.md">HYPOTHESES.md</a></div></div>
<div class="card"><h2>Состояние данных</h2>
<p>Свечи Binance, 9 монет. Отставание последней свечи: до <b class="{"pass" if worst_lag < 30 else "fail"}">{worst_lag:.0f} ч</b>{" — данные свежие" if worst_lag < 30 else " — данные устарели, проверь автозапуск"}.</p>
<div class="note">Это не финансовая рекомендация. Результаты бэктеста и paper trading не гарантируют будущей доходности.</div></div>
</main>"""
    head = '<title>Анализатор крипты</title><meta name="claude:viewport-fit-sides" content="cover">'
    page = (f'<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">{head}'
            f'<style>{CSS}</style></head><body>{content}</body></html>')
    out = ROOT / "dashboard.html"
    out.write_text(page, encoding="utf-8")
    # версия для публикации: без обёртки документа и без ссылок на локальные файлы
    web = re.sub(r'<a href="(?:reports/[^"]+|HYPOTHESES\.md)">([^<]*)</a>', "", content)
    web = web.replace("Полный журнал: ", "Полный журнал: HYPOTHESES.md в папке проекта")
    (ROOT / "publish").mkdir(exist_ok=True)
    (ROOT / "publish" / "dashboard.html").write_text(f"{head}<style>{CSS}</style>{web}", encoding="utf-8")
    return out
