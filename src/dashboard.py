"""Дашборд: одна HTML-страница с вкладками «Обзор», «Радар», «Исследования».
Данные считаются в Python и встраиваются как JSON; графики рисует небольшой скрипт на странице (без библиотек)."""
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
        kind = "open" if not st else ("pass" if re.search(r"прош[её]л", s) and "нет" not in s.split(",")[0] else "fail")
        rid = title.split(" ")[0]
        out.append({"id": rid, "title": title.split("—", 1)[-1].strip(), "status": s.strip(" ."), "kind": kind})
    return out


def _series(s: pd.Series, digits=2) -> list:
    s = s.dropna()
    return [[pd.Timestamp(i).strftime("%Y-%m-%d"), round(float(v), digits)] for i, v in s.items()]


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
    }


# ---------- страница ----------

CSS = r"""
:root{
  /* Терминал наблюдателя: спокойная сетка карточек, цвет только для состояния рынка */
  --bg:#f3f5f8;--surface:#ffffff;--surface-2:#f7f9fc;--ink:#141a22;--muted:#5d6878;--line:#e2e7ee;
  --accent:#2f5bd3;--good:#15803d;--bad:#c2410c;--warn:#a16207;--neutral:#94a0b2;
  --good-bg:#e7f5ec;--bad-bg:#fdeee6;--warn-bg:#fbf3dc;--neutral-bg:#eef1f5;
  --font:'IBM Plex Sans',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;
  --mono:'IBM Plex Mono',ui-monospace,'SFMono-Regular',Menlo,Consolas,monospace;
}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
  --bg:#0d1117;--surface:#151b24;--surface-2:#1b2230;--ink:#e6eaf0;--muted:#9aa5b5;--line:#263041;
  --accent:#7aa2ff;--good:#4ade80;--bad:#fb923c;--warn:#facc15;--neutral:#6b7686;
  --good-bg:#12291c;--bad-bg:#2e1a10;--warn-bg:#2b250e;--neutral-bg:#1c2330;color-scheme:dark}}
:root[data-theme="dark"]{
  --bg:#0d1117;--surface:#151b24;--surface-2:#1b2230;--ink:#e6eaf0;--muted:#9aa5b5;--line:#263041;
  --accent:#7aa2ff;--good:#4ade80;--bad:#fb923c;--warn:#facc15;--neutral:#6b7686;
  --good-bg:#12291c;--bad-bg:#2e1a10;--warn-bg:#2b250e;--neutral-bg:#1c2330;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 var(--font)}
.wrap{max-width:1040px;margin:0 auto;padding-block:18px 40px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
header{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:baseline;justify-content:space-between;margin-bottom:12px}
h1{font-size:21px;margin:0;letter-spacing:-.01em;text-wrap:balance}
.sub{color:var(--muted);font-size:13px}
nav{display:flex;gap:4px;background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:4px;margin-bottom:14px;overflow-x:auto}
nav a{flex:1;text-align:center;padding:8px 12px;border-radius:7px;color:var(--muted);text-decoration:none;font-weight:600;font-size:14px;white-space:nowrap}
nav a[aria-current="page"]{background:var(--surface-2);color:var(--ink);box-shadow:inset 0 0 0 1px var(--line)}
nav a:focus-visible,button:focus-visible,th:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.grid{display:grid;gap:12px}
.g4{grid-template-columns:repeat(4,minmax(0,1fr))}.g2{grid-template-columns:repeat(2,minmax(0,1fr))}.g3{grid-template-columns:repeat(3,minmax(0,1fr))}
@media (max-width:760px){.g4{grid-template-columns:repeat(2,minmax(0,1fr))}.g2,.g3{grid-template-columns:minmax(0,1fr)}}
.card{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:14px 16px;min-width:0}
.card h2{font-size:12px;margin:0 0 10px;color:var(--muted);font-weight:600;text-transform:uppercase;letter-spacing:.06em}
.kpi .v{font:600 clamp(18px,4.6vw,23px)/1.2 var(--mono);font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.kpi .s{font-size:12px;color:var(--muted);margin-top:2px}
.num{font-family:var(--mono);font-variant-numeric:tabular-nums}
.status{display:flex;gap:12px;align-items:flex-start}
.dot{width:10px;height:10px;border-radius:50%;margin-top:7px;flex:none}
.regime{display:flex;gap:14px;align-items:center;flex-wrap:wrap}
.badge{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border-radius:99px;font-size:13px;font-weight:600}
.t-good{background:var(--good-bg);color:var(--good)}.t-bad{background:var(--bad-bg);color:var(--bad)}.t-warn{background:var(--warn-bg);color:var(--warn)}.t-neutral{background:var(--neutral-bg);color:var(--muted)}
.c-good{color:var(--good)}.c-bad{color:var(--bad)}.c-warn{color:var(--warn)}.c-muted{color:var(--muted)}
.meter{height:8px;background:var(--neutral-bg);border-radius:4px;overflow:hidden}.meter b{display:block;height:100%;border-radius:4px}
.row{display:flex;justify-content:space-between;gap:10px;padding:6px 0;border-bottom:1px solid var(--line);font-size:14px}.row:last-child{border:0}
.scroll{overflow-x:auto;margin:0 -4px;padding:0 4px}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:8px 6px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th{color:var(--muted);font-weight:500;font-size:12px;user-select:none}
th[data-k]{cursor:pointer}th[data-k]:hover{color:var(--ink)}th[aria-sort]::after{content:" ↓";font-size:11px}th[aria-sort="ascending"]::after{content:" ↑"}
td:first-child,th:first-child{text-align:left}
td.wrap,th.wrap{white-space:normal;text-align:left}
.chart{position:relative}.chart svg{display:block;width:100%;height:auto;overflow:visible}
.chart .tip{position:absolute;pointer-events:none;background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:6px 9px;font-size:12px;box-shadow:0 6px 20px rgb(0 0 0 / .12);white-space:nowrap;display:none;z-index:2}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:13px;margin-bottom:6px;color:var(--muted)}.legend i{display:inline-block;width:12px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
.legend b{color:var(--ink);font-family:var(--mono);font-weight:600}
.note{font-size:12px;color:var(--muted);margin-top:8px;max-width:72ch}
.empty{color:var(--muted);font-size:14px;padding:18px 0;text-align:center}
section[hidden]{display:none!important}
.spark{width:96px;height:26px;display:block}
@media (prefers-reduced-motion:no-preference){.meter b{transition:width .6s ease}}
.hyp{padding:10px 0;border-bottom:1px solid var(--line);display:grid;gap:2px}.hyp:last-child{border:0}
.hyp-h{display:flex;gap:10px;align-items:center}
footer{color:var(--muted);font-size:12px;margin-top:18px;max-width:80ch}
"""

JS = r"""
const D = JSON.parse(document.getElementById('data').textContent);
const $ = (s, r=document) => r.querySelector(s);
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const fmtN = (x, d=0) => x==null||isNaN(x) ? '—' : x.toLocaleString('ru-RU',{minimumFractionDigits:d,maximumFractionDigits:d});
const fmtP = (x, d=1, sign=true) => x==null||isNaN(x) ? '—' : (sign&&x>0?'+':'')+(x*100).toLocaleString('ru-RU',{minimumFractionDigits:d,maximumFractionDigits:d})+'%';
const fmtPrice = x => x>=1000 ? fmtN(x,0) : x>=1 ? fmtN(x,2) : fmtN(x,4);
const tone = x => x>0 ? 'c-good' : x<0 ? 'c-bad' : 'c-muted';
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

/* ---------- линейный график с подсказкой ---------- */
function lineChart(el, series, {pct=false, unit='', height=230, yfmt, ymin, ymax}={}) {
  series = series.filter(s => s.data && s.data.length >= 2);
  if (!series.length) { el.innerHTML = '<div class="empty">'+(el.dataset.empty||'Данных пока мало')+'</div>'; return; }
  const W = 760, H = height, L = 58, R = 14, T = 10, B = 26;
  const xs = [...new Set(series.flatMap(s => s.data.map(p => p[0])))].sort();
  const xi = new Map(xs.map((x,i)=>[x,i]));
  const all = series.flatMap(s => s.data.map(p => p[1]));
  let lo = Math.min(...all), hi = Math.max(...all); const pad = (hi-lo)*.08 || Math.abs(hi)*.02 || 1; lo -= pad; hi += pad;
  if (ymin!=null) lo = ymin; if (ymax!=null) hi = ymax;
  const fx = i => L + (W-L-R) * (xs.length>1 ? i/(xs.length-1) : .5);
  const fy = v => T + (H-T-B) * (1 - (v-lo)/(hi-lo));
  const yf = yfmt || (v => pct ? (v>0?'+':'')+fmtN(v,0)+'%' : fmtN(v,0));
  let g = '';
  for (let k=0;k<=4;k++){ const v = lo+(hi-lo)*k/4; g += `<line x1="${L}" x2="${W-R}" y1="${fy(v)}" y2="${fy(v)}" stroke="${css('--line')}"/><text x="${L-8}" y="${fy(v)+4}" fill="${css('--muted')}" font-size="11" text-anchor="end" font-family="${css('--mono')}">${yf(v)}</text>`; }
  if (pct && lo<0 && hi>0) g += `<line x1="${L}" x2="${W-R}" y1="${fy(0)}" y2="${fy(0)}" stroke="${css('--muted')}" stroke-dasharray="3 3"/>`;
  [0, Math.floor((xs.length-1)/2), xs.length-1].forEach(i => { const [y,m,d] = xs[i].split('-'); g += `<text x="${fx(i)}" y="${H-6}" fill="${css('--muted')}" font-size="11" text-anchor="${i==0?'start':i==xs.length-1?'end':'middle'}">${d}.${m}.${y.slice(2)}</text>`; });
  let paths = '', leg = '';
  series.forEach(s => {
    const col = css(s.color);
    const pts = s.data.map(p => `${fx(xi.get(p[0])).toFixed(1)},${fy(p[1]).toFixed(1)}`).join(' ');
    if (s.area) { const f = s.data[0], l = s.data[s.data.length-1];
      paths += `<polygon points="${fx(xi.get(f[0]))},${H-B} ${pts} ${fx(xi.get(l[0]))},${H-B}" fill="${col}" opacity=".08"/>`; }
    paths += `<polyline points="${pts}" fill="none" stroke="${col}" stroke-width="${s.width||2}" stroke-linejoin="round" ${s.dash?'stroke-dasharray="5 4"':''}/>`;
    const last = s.data[s.data.length-1];
    paths += `<circle cx="${fx(xi.get(last[0]))}" cy="${fy(last[1])}" r="3.5" fill="${col}"/>`;
    leg += `<span><i style="background:${col}"></i>${esc(s.name)} <b>${pct?(last[1]>0?'+':'')+fmtN(last[1],1)+'%':fmtN(last[1],0)+unit}</b></span>`;
  });
  el.innerHTML = `<div class="legend">${leg}</div><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(el.dataset.label||'график')}">${g}${paths}<line class="cross" y1="${T}" y2="${H-B}" stroke="${css('--muted')}" stroke-width="1" opacity="0"/></svg><div class="tip"></div>`;
  const svg = $('svg', el), tip = $('.tip', el), cross = $('.cross', el);
  const maps = series.map(s => new Map(s.data));
  const move = ev => {
    const r = svg.getBoundingClientRect(); const px = (ev.clientX - r.left) / r.width * W;
    const i = Math.max(0, Math.min(xs.length-1, Math.round((px-L)/(W-L-R)*(xs.length-1))));
    const x = fx(i); cross.setAttribute('x1',x); cross.setAttribute('x2',x); cross.setAttribute('opacity',.5);
    const [y,m,d] = xs[i].split('-');
    tip.innerHTML = `<div class="c-muted">${d}.${m}.${y}</div>` + series.map((s,k)=>{const v=maps[k].get(xs[i]); return v==null?'':`<div><span style="color:${css(s.color)}">●</span> ${esc(s.name)}: <b class="num">${pct?(v>0?'+':'')+fmtN(v,1)+'%':fmtN(v,0)+unit}</b></div>`}).join('');
    tip.style.display='block';
    const tx = x / W * r.width; tip.style.left = Math.min(r.width - tip.offsetWidth - 4, Math.max(4, tx + 12)) + 'px'; tip.style.top = '28px';
  };
  svg.addEventListener('pointermove', move); svg.addEventListener('pointerdown', move);
  svg.addEventListener('pointerleave', ()=>{tip.style.display='none'; cross.setAttribute('opacity',0);});
}

function spark(data, ema, up) {
  const v = data.filter(x=>x!=null), e = (ema||[]).filter(x=>x!=null);
  const all = v.concat(e); const lo = Math.min(...all), hi = Math.max(...all);
  const fx = (i,n) => 2 + 92 * i/(n-1), fy = x => 24 - 22*(x-lo)/((hi-lo)||1);
  const line = (arr, col, w, dash) => `<polyline points="${arr.map((x,i)=>x==null?'':fx(i,arr.length).toFixed(1)+','+fy(x).toFixed(1)).filter(Boolean).join(' ')}" fill="none" stroke="${col}" stroke-width="${w}" ${dash?'stroke-dasharray="2 2"':''}/>`;
  return `<svg class="spark" viewBox="0 0 96 26" aria-hidden="true">${line(ema||[], css('--neutral'),1,true)}${line(data, css(up?'--good':'--bad'),1.6)}</svg>`;
}

/* ---------- обзор ---------- */
function renderOverview() {
  const k = D.kpi, r = D.run;
  const st = r.ok===false ? ['--bad','Последний запуск завершился с ошибкой'] : r.when==null ? ['--warn','Автозапуск ещё не выполнялся'] : D.data_lag_h>30 ? ['--warn','Данные устарели'] : ['--good','Система работает'];
  $('#status').innerHTML = `<div class="status"><span class="dot" style="background:${css(st[0])}"></span><div><b>${st[1]}</b><div class="sub">Последний запуск: ${esc(r.when||'—')}. ${esc((r.text||'').split('\n')[0])}</div></div></div>`;
  const diff = k.worst_diff==null ? ['—','c-muted'] : [fmtN(k.worst_diff,2)+'%', k.worst_diff<2?'c-good':'c-bad'];
  $('#kpis').innerHTML = `
   <div class="card kpi"><h2>Виртуальный капитал</h2><div class="v">${fmtN(k.value,0)}</div><div class="s">USDT · <span class="${tone(k.chg)}">${fmtP(k.chg,2)}</span> с ${esc(k.start||'—')}</div></div>
   <div class="card kpi"><h2>В рынке</h2><div class="v">${k.in} / ${k.n}</div><div class="s">кэш ${fmtP(k.cash,0,false)}</div></div>
   <div class="card kpi"><h2>Следующий ребаланс</h2><div class="v">${esc(k.next_reb)}</div><div class="s">раз в 7 дней</div></div>
   <div class="card kpi"><h2>Расхождение с бэктестом</h2><div class="v ${diff[1]}">${diff[0]}</div><div class="s">${k.worst_diff==null?'появится через 2 дня · ':''}день ${k.days} из ~90 · норма &lt; 2%</div></div>`;
  const g = D.regime;
  $('#regime-short').innerHTML = `<div class="regime"><span class="badge t-${g.tone}">Режим: ${esc(g.name)}</span><span class="sub">${esc(g.text)}</span></div>
    <div class="grid g3" style="margin-top:12px">
     <div><div class="sub">BTC от EMA50</div><div class="num ${tone(g.btc_vs_ema50)}" style="font-size:18px">${fmtP(g.btc_vs_ema50)}</div></div>
     <div><div class="sub">Монет выше EMA50</div><div class="num" style="font-size:18px">${fmtN(g.breadth*100,0)}%</div></div>
     <div><div class="sub">Волатильность BTC, 30д</div><div class="num" style="font-size:18px">${fmtP(g.btc_vol30,0,false)} <span class="sub">· выше, чем ${fmtN(g.btc_vol_pctile*100,0)}% дней года</span></div></div></div>`;
  lineChart($('#eq'), [{name:'Paper trading', data:D.equity.paper||[], color:'--accent', area:true}, {name:'Бэктест за те же дни', data:D.equity.bt||[], color:'--neutral', dash:true}], {unit:' USDT'});
  const pos = D.coins.slice().sort((a,b)=>b.dist50-a.dist50);
  $('#signals').innerHTML = pos.map(c => {
    const w = Math.min(50, Math.abs(c.dist50)/0.3*50);
    return `<div class="row"><span style="min-width:56px"><b>${esc(c.coin)}</b></span>
     <span style="flex:1;display:flex;align-items:center;gap:10px"><span class="meter" style="flex:1;position:relative;background:var(--neutral-bg)"><span style="position:absolute;left:50%;top:-2px;width:1px;height:12px;background:var(--muted)"></span><b style="position:absolute;left:${c.dist50>=0?50:50-w}%;width:${w}%;background:${css(c.in?'--good':'--neutral')}"></b></span></span>
     <span class="num ${tone(c.dist50)}" style="min-width:64px;text-align:right">${fmtP(c.dist50)}<div class="sub" style="font-size:11px">сейчас ${fmtP(c.live_dist)}</div></span>
     <span class="badge ${c.in?'t-good':'t-neutral'}" style="min-width:74px;justify-content:center">${c.in?'в рынке':'кэш'}</span></div>`; }).join('');
  const flips = D.coins.filter(c => c.live_in !== c.in);
  $('#live').innerHTML = `<div class="row"><span>Цены на</span><span class="num">${esc(D.live_time||'—')} UTC</span></div>` +
    (flips.length ? flips.map(c=>`<div class="row"><span><b>${esc(c.coin)}</b> ${c.live_in?'поднялась выше':'опустилась ниже'} EMA50</span><span class="badge ${c.live_in?'t-good':'t-warn'}">${c.live_in?'кандидат на вход':'кандидат на выход'}</span></div>`).join('')
      : `<div class="row"><span>Внутри дня сигналы не меняются</span><span class="badge t-neutral">без изменений</span></div>`) +
    `<div class="note">Предварительно: решение принимается только по закрытию дня (00:00 UTC) и исполняется в день ребаланса.</div>`;
  $('#trades').innerHTML = D.trades.length ? `<div class="scroll"><table><tr><th>Время</th><th>Монета</th><th>Действие</th><th>USDT</th><th>Цена</th><th>Комиссия</th></tr>${D.trades.map(t=>`<tr><td>${esc(t.time)}</td><td>${esc(t.symbol.replace('USDT',''))}</td><td class="${t.side=='BUY'?'c-good':'c-bad'}">${t.side=='BUY'?'Покупка':'Продажа'}</td><td class="num">${fmtN(t.usdt,0)}</td><td class="num">${fmtPrice(t.price)}</td><td class="num">${fmtN(t.fee,2)}</td></tr>`).join('')}</table></div>`
    : '<div class="empty">Сделок пока нет: все монеты ниже EMA50, портфель в кэше. Так и должно быть по правилу.</div>';
}

/* ---------- радар ---------- */
let sortKey = 'rank28', sortAsc = true;
function renderRadar() {
  const g = D.regime;
  $('#regime-full').innerHTML = `<div class="regime"><span class="badge t-${g.tone}">${esc(g.name)}</span><span class="sub">${esc(g.text)}</span></div>
   <div style="margin-top:12px">
    <div class="row"><span>BTC</span><span class="num">${fmtN(g.btc,0)} USDT</span></div>
    <div class="row"><span>BTC от EMA50 / EMA200</span><span class="num"><span class="${tone(g.btc_vs_ema50)}">${fmtP(g.btc_vs_ema50)}</span> / <span class="${tone(g.btc_vs_ema200)}">${fmtP(g.btc_vs_ema200)}</span></span></div>
    <div class="row"><span>Ширина рынка (выше EMA50)</span><span class="num">${fmtN(g.breadth*100,0)}% · ${Math.round(g.breadth*D.coins.length)} из ${D.coins.length}</span></div>
    <div class="row"><span>Волатильность BTC, 30д</span><span class="num">${fmtP(g.btc_vol30,0,false)} · перцентиль ${fmtN(g.btc_vol_pctile*100,0)}</span></div></div>
   <div class="note">Режим — описание, а не сигнал. Торгует только правило стратегии B.</div>`;
  lineChart($('#btc'), [{name:'BTC', data:D.btc.close, color:'--ink', width:1.6}, {name:'EMA50', data:D.btc.ema50, color:'--accent'}, {name:'EMA200', data:D.btc.ema200, color:'--warn', dash:true}], {unit:''});
  lineChart($('#breadth'), [{name:'Монет выше EMA50', data:D.breadth, color:'--accent', area:true}], {yfmt: v=>fmtN(v,0)+'%', unit:'%', ymin:0, ymax:100});
  const cols = [['coin','Монета'],['spark','90 дней'],['close','Цена'],['ret7','7 дн'],['ret28','28 дн'],['rank28','Сила'],['dist50','От EMA50'],['live_dist','Сейчас'],['to_signal','До сигнала'],['vol30','Вол-ть'],['dd_1y','От max года']];
  const rows = D.coins.slice().sort((a,b)=> (sortAsc?1:-1)*((a[sortKey]>b[sortKey])-(a[sortKey]<b[sortKey])));
  $('#coins').innerHTML = `<div class="scroll"><table><thead><tr>${cols.map(([k,n])=>k=='spark'?`<th>${n}</th>`:`<th data-k="${k}" tabindex="0" ${k==sortKey?`aria-sort="${sortAsc?'ascending':'descending'}"`:''}>${n}</th>`).join('')}</tr></thead><tbody>${rows.map(c=>`<tr>
     <td><b>${esc(c.coin)}</b></td><td>${spark(c.spark,c.spark_ema,c.in)}</td><td class="num">${fmtPrice(c.close)}</td>
     <td class="num ${tone(c.ret7)}">${fmtP(c.ret7)}</td><td class="num ${tone(c.ret28)}">${fmtP(c.ret28)}</td><td class="num">${c.rank28}</td>
     <td class="num ${tone(c.dist50)}">${fmtP(c.dist50)}</td><td class="num ${tone(c.live_dist)}">${fmtP(c.live_dist)}</td><td class="num">${c.in?'<span class="c-good">в рынке</span>':'+'+fmtN(c.to_signal*100,1)+'%'}</td>
     <td class="num">${fmtP(c.vol30,0,false)}</td><td class="num ${tone(c.dd_1y)}">${fmtP(c.dd_1y,0)}</td></tr>`).join('')}</tbody></table></div>
   <div class="note">«До сигнала» — на сколько монета должна вырасти до EMA50 (приближённо: EMA тоже сдвигается). «Сила» — место по доходности за 28 дней. Нажми на заголовок, чтобы отсортировать.</div>`;
  document.querySelectorAll('#coins th[data-k]').forEach(th => { const go = () => { const k = th.dataset.k; sortAsc = sortKey===k ? !sortAsc : (k=='rank28'||k=='coin'); sortKey = k; renderRadar(); };
    th.addEventListener('click', go); th.addEventListener('keydown', e => { if (e.key==='Enter'||e.key===' ') { e.preventDefault(); go(); } }); });
  const dv = D.deriv;
  const fmtUsd = x => x>=1e9 ? fmtN(x/1e9,2)+' млрд $' : fmtN(x/1e6,0)+' млн $';
  $('#deriv').innerHTML = dv ? `<div class="scroll"><table><tr><th>Монета</th><th>Funding за 8ч</th><th>Funding, годовых</th><th>Открытый интерес</th><th>OI за 7 дней</th></tr>${Object.entries(dv.rows).map(([c,x])=>`<tr><td><b>${esc(c)}</b></td><td class="num ${tone(x.funding_8h)}">${fmtP(x.funding_8h,4)}</td><td class="num ${x.funding_ann>0.3?'c-warn':''}">${fmtP(x.funding_ann,1)}</td><td class="num">${fmtUsd(x.oi_usd)}</td><td class="num ${tone(x.oi_chg7)}">${x.oi_chg7==null?'—':fmtP(x.oi_chg7)}</td></tr>`).join('')}</table></div>
      <div class="note">Источник: ${esc(dv.source)}${dv.source=='Hyperliquid'?' (Bybit недоступен из облака; funding начисляется каждый час, показан в пересчёте на 8 часов; истории OI нет)':''}. Высокий funding и быстрый рост OI означают перегрев лонгов. По проверкам H001/H002 это фон, а не торговый сигнал.</div>`
    : '<div class="empty">Данные по деривативам сейчас недоступны.</div>';
}

/* ---------- исследования ---------- */
function renderResearch() {
  lineChart($('#ctx'), [{name:'Стратегия B', data:D.ctx.b, color:'--accent', area:true}, {name:'Равные веса, всегда в рынке', data:D.ctx.base, color:'--neutral', dash:true}], {pct:true});
  const lab = {pass:['t-good','прошла'], fail:['t-bad','закрыта'], open:['t-warn','в работе']};
  $('#hyps').innerHTML = D.hyps.map(h=>`<div class="hyp"><div class="hyp-h"><b class="num">${esc(h.id)}</b><span class="badge ${lab[h.kind][0]}">${lab[h.kind][1]}</span></div><div>${esc(h.title)}</div><div class="sub">${esc(h.status)}</div></div>`).join('');
  const n = D.hyps.length, p = D.hyps.filter(h=>h.kind=='pass').length;
  $('#hyp-sum').textContent = `${n} гипотез проверено, ${p} прошла финальный тест.`;
}

/* ---------- вкладки ---------- */
const TABS = ['overview','radar','research'];
function route() {
  const t = TABS.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'overview';
  TABS.forEach(x => { $('#'+x).hidden = x!==t; const a = $(`nav a[href="#${x}"]`); a.toggleAttribute('aria-current', x===t); if (x===t) a.setAttribute('aria-current','page'); });
  ({overview:renderOverview, radar:renderRadar, research:renderResearch})[t]();
}
window.addEventListener('hashchange', route);
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', route);
new MutationObserver(route).observe(document.documentElement, {attributes:true, attributeFilter:['data-theme']});
route();
"""

BODY = """<div class="wrap">
<header><div><h1>Анализатор крипты</h1><div class="sub">Paper trading стратегии B · 9 монет · тренд-фильтр EMA50 · виртуальные деньги</div></div>
<div class="sub">Обновлено {updated} UTC</div></header>
<nav aria-label="Разделы"><a href="#overview">Обзор</a><a href="#radar">Радар рынка</a><a href="#research">Исследования</a></nav>

<section id="overview" class="grid">
 <div class="card" id="status"></div>
 <div class="grid g4" id="kpis"></div>
 <div class="card"><h2>Состояние рынка</h2><div id="regime-short"></div></div>
 <div class="grid g2">
  <div class="card"><h2>Капитал paper trading</h2><div class="chart" id="eq" data-label="Капитал paper trading" data-empty="График появится через 2 дня работы."></div>
   <div class="note">Если линии расходятся больше чем на 2%, это повод искать ошибку исполнения или в модели.</div></div>
  <div class="card"><h2>Сигналы стратегии</h2><div id="signals"></div>
   <div class="note">Расстояние закрытия от EMA50. Монета в портфеле, если закрытие выше; веса меняются только в день ребаланса.</div></div>
 </div>
 <div class="card"><h2>Внутри дня</h2><div id="live"></div></div>
 <div class="card"><h2>Последние сделки</h2><div id="trades"></div></div>
</section>

<section id="radar" class="grid" hidden>
 <div class="grid g2">
  <div class="card"><h2>Режим рынка</h2><div id="regime-full"></div></div>
  <div class="card"><h2>BTC за год</h2><div class="chart" id="btc" data-label="Цена BTC и скользящие средние"></div></div>
 </div>
 <div class="card"><h2>Ширина рынка: доля монет выше EMA50</h2><div class="chart" id="breadth" data-label="Ширина рынка"></div></div>
 <div class="card"><h2>Монеты</h2><div id="coins"></div></div>
 <div class="card"><h2>Деривативы</h2><div id="deriv"></div></div>
</section>

<section id="research" class="grid" hidden>
 <div class="card"><h2>Как стратегия B вела себя в 2026 (бэктест)</h2><div class="chart" id="ctx" data-label="Стратегия B против рынка в 2026"></div>
  <div class="note">2026 — медвежий год, на нём правило проходило финальный тест. В бычьем 2024–2025 оно отставало от рынка почти втрое: это страховка, а не источник прибыли.</div></div>
 <div class="card"><h2>Журнал гипотез</h2><p id="hyp-sum" class="sub" style="margin-top:0"></p><div id="hyps"></div>
  <div class="note">Критерий каждой гипотезы записан до запуска. Провалы не удаляются: они так же ценны, как успехи.</div></div>
</section>

<footer>Это исследовательский проект, а не финансовая рекомендация. Бэктест и paper trading не гарантируют будущей доходности.</footer>
</div>"""

FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
         '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@400;500;600&display=swap">')


def build() -> Path:
    data = collect()
    payload = json.dumps(data, ensure_ascii=False, default=lambda o: None if isinstance(o, float) and np.isnan(o) else str(o))
    payload = payload.replace("NaN", "null").replace("</", "<\\/")
    head = '<title>Анализатор крипты</title><meta name="claude:viewport-fit-sides" content="cover">'
    content = (f'{FONTS}<style>{CSS}</style>{BODY.format(updated=E(data["updated"]))}'
               f'<script type="application/json" id="data">{payload}</script><script>{JS}</script>')
    page = (f'<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">{head}</head>'
            f'<body>{content}</body></html>')
    out = ROOT / "dashboard.html"
    out.write_text(page, encoding="utf-8")
    (ROOT / "publish").mkdir(exist_ok=True)
    (ROOT / "publish" / "dashboard.html").write_text(f"{head}{content}", encoding="utf-8")
    return out
