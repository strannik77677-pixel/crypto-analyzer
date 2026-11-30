const D = JSON.parse(document.getElementById('data').textContent);
const $ = (s, r = document) => r.querySelector(s);
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const ic = (name, cls = '') => `<svg class="i ${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const fmtN = (x, d = 0) => x == null || isNaN(x) ? '—' : x.toLocaleString('ru-RU', {minimumFractionDigits: d, maximumFractionDigits: d});
const fmtP = (x, d = 1, sign = true) => x == null || isNaN(x) ? '—' : (sign && x > 0 ? '+' : '') + (x * 100).toLocaleString('ru-RU', {minimumFractionDigits: d, maximumFractionDigits: d}) + '%';
const fmtPrice = x => x >= 1000 ? fmtN(x, 0) : x >= 1 ? fmtN(x, 2) : fmtN(x, 4);
const tone = x => x > 0 ? 'c-good' : x < 0 ? 'c-bad' : 'c-muted';
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const REG = {good: ['bull', 'c-good'], bad: ['bear', 'c-bad'], warn: ['swap', 'c-warn']};

/* аватар монеты: цвет из тикера, без логотипов бирж и проектов */
function avatar(t) {
  let h = 0; for (const ch of t) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return `<span class="av" style="background:linear-gradient(135deg,hsl(${h} 62% 46%),hsl(${(h + 40) % 360} 62% 36%))">${esc(t.slice(0, 3))}</span>`;
}
const coin = t => `<span class="coin">${avatar(t)}${esc(t)}</span>`;

/* ---------- линейный график с подсказкой ---------- */
function lineChart(el, series, {pct = false, unit = '', height = 240, yfmt, ymin, ymax} = {}) {
  series = series.filter(s => s.data && s.data.length >= 2);
  if (!series.length) { el.innerHTML = `<div class="empty">${ic('clock')}${esc(el.dataset.empty || 'Данных пока мало')}</div>`; return; }
  const W = 760, H = height, L = 60, R = 14, T = 12, B = 28;
  const xs = [...new Set(series.flatMap(s => s.data.map(p => p[0])))].sort();
  const xi = new Map(xs.map((x, i) => [x, i]));
  const all = series.flatMap(s => s.data.map(p => p[1]));
  let lo = Math.min(...all), hi = Math.max(...all); const pad = (hi - lo) * .08 || Math.abs(hi) * .02 || 1; lo -= pad; hi += pad;
  if (ymin != null) lo = ymin; if (ymax != null) hi = ymax;
  const fx = i => L + (W - L - R) * (xs.length > 1 ? i / (xs.length - 1) : .5);
  const fy = v => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
  const yf = yfmt || (v => pct ? (v > 0 ? '+' : '') + fmtN(v, 0) + '%' : fmtN(v, 0));
  const uid = Math.random().toString(36).slice(2, 7);
  let g = '', defs = '';
  for (let k = 0; k <= 4; k++) { const v = lo + (hi - lo) * k / 4;
    g += `<line x1="${L}" x2="${W - R}" y1="${fy(v)}" y2="${fy(v)}" stroke="${css('--line')}"/><text x="${L - 10}" y="${fy(v) + 4}" fill="${css('--muted')}" font-size="11" text-anchor="end" font-family="${css('--mono')}">${yf(v)}</text>`; }
  if (pct && lo < 0 && hi > 0) g += `<line x1="${L}" x2="${W - R}" y1="${fy(0)}" y2="${fy(0)}" stroke="${css('--line-2')}" stroke-dasharray="4 4"/>`;
  [0, Math.floor((xs.length - 1) / 2), xs.length - 1].forEach(i => { const [y, m, d] = xs[i].split('-');
    g += `<text x="${fx(i)}" y="${H - 8}" fill="${css('--muted')}" font-size="11" text-anchor="${i == 0 ? 'start' : i == xs.length - 1 ? 'end' : 'middle'}">${d}.${m}.${y.slice(2)}</text>`; });
  let paths = '', leg = '';
  series.forEach((s, k) => {
    const col = css(s.color);
    const pts = s.data.map(p => `${fx(xi.get(p[0])).toFixed(1)},${fy(p[1]).toFixed(1)}`).join(' ');
    if (s.area) { const f = s.data[0], l = s.data[s.data.length - 1];
      defs += `<linearGradient id="g${uid}${k}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${col}" stop-opacity=".28"/><stop offset="1" stop-color="${col}" stop-opacity="0"/></linearGradient>`;
      paths += `<polygon points="${fx(xi.get(f[0]))},${H - B} ${pts} ${fx(xi.get(l[0]))},${H - B}" fill="url(#g${uid}${k})"/>`; }
    paths += `<polyline points="${pts}" fill="none" stroke="${col}" stroke-width="${s.width || 2}" stroke-linejoin="round" stroke-linecap="round" ${s.dash ? 'stroke-dasharray="5 5"' : ''}/>`;
    const last = s.data[s.data.length - 1], cx = fx(xi.get(last[0])), cy = fy(last[1]);
    paths += `<circle cx="${cx}" cy="${cy}" r="7" fill="${col}" opacity=".18"/><circle cx="${cx}" cy="${cy}" r="3.5" fill="${col}"/>`;
    leg += `<span><i style="background:${col}"></i>${esc(s.name)} <b>${pct ? (last[1] > 0 ? '+' : '') + fmtN(last[1], 1) + '%' : fmtN(last[1], 0) + unit}</b></span>`;
  });
  el.innerHTML = `<div class="legend">${leg}</div><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(el.dataset.label || 'график')}"><defs>${defs}</defs>${g}${paths}<line class="cross" y1="${T}" y2="${H - B}" stroke="${css('--muted')}" stroke-dasharray="3 3" opacity="0"/><g class="dots"></g></svg><div class="tip"></div>`;
  const svg = $('svg', el), tip = $('.tip', el), cross = $('.cross', el), dots = $('.dots', el);
  const maps = series.map(s => new Map(s.data));
  const move = ev => {
    const r = svg.getBoundingClientRect(), px = (ev.clientX - r.left) / r.width * W;
    const i = Math.max(0, Math.min(xs.length - 1, Math.round((px - L) / (W - L - R) * (xs.length - 1))));
    const x = fx(i); cross.setAttribute('x1', x); cross.setAttribute('x2', x); cross.setAttribute('opacity', .6);
    const [y, m, d] = xs[i].split('-');
    dots.innerHTML = series.map((s, k) => { const v = maps[k].get(xs[i]); return v == null ? '' : `<circle cx="${x}" cy="${fy(v)}" r="4" fill="${css('--surface')}" stroke="${css(s.color)}" stroke-width="2"/>`; }).join('');
    tip.innerHTML = `<div class="c-muted" style="margin-bottom:2px">${d}.${m}.${y}</div>` + series.map((s, k) => { const v = maps[k].get(xs[i]);
      return v == null ? '' : `<div><span style="color:${css(s.color)}">●</span> ${esc(s.name)}: <b class="num">${pct ? (v > 0 ? '+' : '') + fmtN(v, 1) + '%' : fmtN(v, 0) + unit}</b></div>`; }).join('');
    tip.style.display = 'block';
    const tx = x / W * r.width; tip.style.left = Math.min(r.width - tip.offsetWidth - 4, Math.max(4, tx + 14)) + 'px'; tip.style.top = '30px';
  };
  svg.addEventListener('pointermove', move); svg.addEventListener('pointerdown', move);
  svg.addEventListener('pointerleave', () => { tip.style.display = 'none'; cross.setAttribute('opacity', 0); dots.innerHTML = ''; });
}

function spark(data, ema, up) {
  const all = data.concat((ema || []).filter(x => x != null)); const lo = Math.min(...all), hi = Math.max(...all);
  const fx = (i, n) => 2 + 96 * i / (n - 1), fy = x => 26 - 24 * (x - lo) / ((hi - lo) || 1);
  const line = (arr, col, w, dash) => `<polyline points="${arr.map((x, i) => x == null ? '' : fx(i, arr.length).toFixed(1) + ',' + fy(x).toFixed(1)).filter(Boolean).join(' ')}" fill="none" stroke="${col}" stroke-width="${w}" stroke-linecap="round" ${dash ? 'stroke-dasharray="2 3"' : ''}/>`;
  return `<svg class="spark" viewBox="0 0 100 28" aria-hidden="true">${line(ema || [], css('--neutral'), 1.2, true)}${line(data, css(up ? '--good' : '--bad'), 1.8)}</svg>`;
}

/* полукруглый индикатор ширины рынка */
function gauge(frac, toneName) {
  const r = 80, cx = 100, cy = 96, a0 = Math.PI, a = Math.PI * (1 - Math.max(0, Math.min(1, frac)));
  const p = t => [cx + r * Math.cos(t), cy - r * Math.sin(t)];
  const [x0, y0] = p(a0), [x1, y1] = p(0), [xv, yv] = p(a);
  const col = css(toneName === 'good' ? '--good' : toneName === 'bad' ? '--bad' : '--warn');
  const ticks = [0, .25, .5, .75, 1].map(f => { const t = Math.PI * (1 - f), [ax, ay] = [cx + 92 * Math.cos(t), cy - 92 * Math.sin(t)], [bx, by] = [cx + 98 * Math.cos(t), cy - 98 * Math.sin(t)];
    return `<line x1="${ax}" y1="${ay}" x2="${bx}" y2="${by}" stroke="${css('--line-2')}" stroke-width="2" stroke-linecap="round"/>`; }).join('');
  return `<svg class="gauge" viewBox="0 0 200 112" role="img" aria-label="Доля монет выше EMA50: ${Math.round(frac * 100)}%">
    <path d="M${x0} ${y0} A${r} ${r} 0 0 1 ${x1} ${y1}" fill="none" stroke="${css('--neutral-bg')}" stroke-width="14" stroke-linecap="round"/>
    ${frac > 0.005 ? `<path d="M${x0} ${y0} A${r} ${r} 0 0 1 ${xv} ${yv}" fill="none" stroke="${col}" stroke-width="14" stroke-linecap="round"/>` : ''}
    ${ticks}<circle cx="${xv}" cy="${yv}" r="6" fill="${css('--surface')}" stroke="${col}" stroke-width="3"/></svg>`;
}

/* ---------- сигнал разворота ---------- */
function renderReversal() {
  const r = D.reversal, el = $('#reversal');
  if (!r || !el) return;
  const cls = ['c-muted', 'c-warn', 'c-good'][r.level], icn = ['dot', 'alert', 'bull'][r.level];
  const steps = ['Нет', 'Признаки', 'Разворот'].map((t, i) =>
    `<span class="badge ${i <= r.level && r.level ? (i === 2 ? 't-good' : 't-warn') : ''}" style="opacity:${i <= r.level ? 1 : .45}">${t}</span>`).join('');
  el.innerHTML = `<div class="card-h"><span class="ico"><svg class="i"><use href="#i-trend-up"/></svg></span><h2>Сигнал разворота</h2><span class="right">по ${r.coins} монетам</span></div>
    <div class="regime-name ${cls}" style="font-size:22px">${ic(icn)}${esc(r.name)}</div>
    <p>${esc(r.text)}</p><div style="display:flex;gap:6px;flex-wrap:wrap;margin:8px 0">${steps}</div>
    <div class="note"><svg class="i"><use href="#i-alert"/></svg>Правило: дно — ширина ниже 30%; признаки — +20 п.п. за 10 дней; разворот — 50%+ три дня подряд. Это оповещение, а не прогноз: стратегия B сама входит по EMA50 монет.</div>`;
}

/* ---------- обзор ---------- */
function renderOverview() {
  renderWide();
  renderReversal();
  const k = D.kpi, r = D.run, g = D.regime, [rico, rcol] = REG[g.tone];
  $('#hero').innerHTML = `<div class="eyebrow">Режим рынка</div>
    <div class="regime-name ${rcol}">${ic(rico)}${esc(g.name)}</div><p>${esc(g.text)}</p>
    <div class="hero-stats">
      <div class="hs"><div class="l">BTC</div><div class="v">${fmtN(g.btc, 0)}</div></div>
      <div class="hs"><div class="l">от EMA50</div><div class="v ${tone(g.btc_vs_ema50)}">${fmtP(g.btc_vs_ema50)}</div></div>
      <div class="hs"><div class="l">от EMA200</div><div class="v ${tone(g.btc_vs_ema200)}">${fmtP(g.btc_vs_ema200)}</div></div>
      <div class="hs"><div class="l">Волатильность 30д</div><div class="v">${fmtP(g.btc_vol30, 0, false)}</div></div></div>`;
  $('#gauge').innerHTML = `<div class="eyebrow">Ширина рынка</div>${gauge(g.breadth, g.tone)}
    <div class="gauge-v">${fmtN(g.breadth * 100, 0)}%</div>
    <div class="gauge-l">монет выше EMA50: ${Math.round(g.breadth * D.coins.length)} из ${D.coins.length}</div>`;
  const diff = k.worst_diff == null ? ['—', 'c-muted', 'появится через 2 дня'] : [fmtN(k.worst_diff, 2) + '%', k.worst_diff < 2 ? 'c-good' : 'c-bad', 'норма < 2%'];
  const kp = (icon, label, v, s, cls = '') => `<div class="card kpi"><div class="top-row"><span>${label}</span>${ic(icon)}</div><div class="v ${cls}">${v}</div><div class="s">${s}</div></div>`;
  $('#kpis').innerHTML =
    kp('wallet', 'Виртуальный капитал', fmtN(k.value, 0), `USDT · <span class="${tone(k.chg)}">${fmtP(k.chg, 2)}</span> с ${esc(k.start || '—')}`) +
    kp('layers', 'В рынке', `${k.in}<span class="c-muted"> / ${k.n}</span>`, `кэш ${fmtP(k.cash, 0, false)}`) +
    kp('calendar', 'Следующий ребаланс', esc(k.next_reb), 'раз в 7 дней') +
    kp('scale', 'Расхождение с бэктестом', diff[0], `${diff[2]} · день ${k.days} из ~90`, diff[1]);
  lineChart($('#eq'), [{name: 'Paper trading', data: D.equity.paper || [], color: '--accent', area: true}, {name: 'Бэктест', data: D.equity.bt || [], color: '--neutral', dash: true}], {unit: ' USDT'});
  $('#signals').innerHTML = D.coins.slice().sort((a, b) => b.dist50 - a.dist50).map(c => {
    const w = Math.min(50, Math.abs(c.dist50) / .3 * 50);
    return `<div class="sig clickable" data-coin="${esc(c.coin)}" tabindex="0" role="button" aria-label="Подробнее: ${esc(c.coin)}">${coin(c.coin)}
      <div class="track"><span class="mid"></span><b style="left:${c.dist50 >= 0 ? 50 : 50 - w}%;width:${w}%;background:${css(c.in ? '--good' : '--neutral')}"></b></div>
      <span class="num" style="text-align:right"><span class="${tone(c.dist50)}">${fmtP(c.dist50)}</span><br><span class="c-muted" style="font-size:11.5px">${fmtP(c.live_dist)}</span></span>
      <span class="badge ${c.in ? 't-good' : 't-neutral'}">${ic(c.in ? 'check' : 'dot')}${c.in ? 'в рынке' : 'кэш'}</span></div>`; }).join('');
  $('#live-time').textContent = D.live_time ? `цены на ${D.live_time} UTC` : '';
  const flips = D.coins.filter(c => c.live_in !== c.in);
  $('#live').innerHTML = (flips.length ? flips.map(c => `<div class="row"><span class="k">${coin(c.coin)} ${c.live_in ? 'поднялась выше' : 'опустилась ниже'} EMA50</span>
      <span class="badge ${c.live_in ? 't-good' : 't-warn'}">${ic(c.live_in ? 'trend-up' : 'trend-down')}${c.live_in ? 'кандидат на вход' : 'кандидат на выход'}</span></div>`).join('')
    : `<div class="empty">${ic('pulse')}Внутри дня сигналы не меняются</div>`) +
    `<div class="note">${ic('clock')}Предварительно: решение принимается только по закрытию дня (00:00 UTC) и исполняется в день ребаланса.</div>`;
  $('#trades').innerHTML = D.trades.length ? `<div class="scroll"><table><thead><tr><th>Время</th><th>Монета</th><th>Действие</th><th>USDT</th><th>Цена</th></tr></thead><tbody>${D.trades.map(t => `<tr><td class="c-muted">${esc(t.time)}</td><td>${coin(t.symbol.replace('USDT', ''))}</td><td><span class="badge ${t.side == 'BUY' ? 't-good' : 't-bad'}">${ic(t.side == 'BUY' ? 'trend-up' : 'trend-down')}${t.side == 'BUY' ? 'Покупка' : 'Продажа'}</span></td><td class="num">${fmtN(t.usdt, 0)}</td><td class="num">${fmtPrice(t.price)}</td></tr>`).join('')}</tbody></table></div>`
    : `<div class="empty">${ic('shield')}Сделок пока нет: все монеты ниже EMA50, портфель в кэше.<br>Так и должно быть по правилу.</div>`;
  const st = r.ok === false ? ['alert', 't-bad', 'Последний запуск завершился с ошибкой'] : r.when == null ? ['clock', 't-warn', 'Автозапуск ещё не выполнялся']
    : D.data_lag_h > 30 ? ['alert', 't-warn', 'Данные устарели'] : ['check', 't-good', 'Система работает'];
  $('#status').innerHTML = `<div class="status"><span class="ico ${st[1]}">${ic(st[0], 'lg')}</span><div><b>${st[2]}</b>
    <div class="tag">Последний запуск: ${esc(r.when || '—')} · ${esc((r.text || '').split('\n')[0])}</div></div>
    <span class="badge t-neutral" style="margin-left:auto">${ic('database')}данные: ${D.data_lag_h < 30 ? 'свежие' : 'устарели'}</span></div>`;
  $('#pulse').style.background = css(st[1] === 't-good' ? '--good' : st[1] === 't-bad' ? '--bad' : '--warn');
}

function renderWide() {
  const w = D.wide, el = $('#wide');
  if (!w) { el.innerHTML = `<div class="card-h"><span class="ico">${ic('globe')}</span><h2>Портфель B-43</h2></div><div class="empty">${ic('clock')}Запустится при следующем облачном прогоне.</div>`; return; }
  const st = (l, v, cls = '') => `<div class="stat"><div class="l">${l}</div><div class="v ${cls}">${v}</div></div>`;
  el.innerHTML = `<div class="card-h"><span class="ico">${ic('globe')}</span><h2>Портфель B-43 · то же правило на 43 монетах</h2><span class="right">с ${esc(w.start)}</span></div>
    <div class="wide-top">${st('Капитал', fmtN(w.value, 0) + ' <span class="c-muted" style="font-size:12px">USDT</span>')}${st('С начала', fmtP(w.chg, 2), tone(w.chg))}
      ${st('В рынке', `${w.in} / ${w.n}`)}${st('Следующий ребаланс', esc(w.next_reb))}</div>
    <div class="chips">${w.coins.map(c => `<span class="chip ${c.in ? 'in' : ''}" title="${esc(c.coin)}: ${fmtP(c.dist50)} от EMA50"><span class="d" style="background:${css(c.in ? '--good' : '--neutral')}"></span>${esc(c.coin)} <span class="p">${fmtP(c.dist50, 0)}</span></span>`).join('')}</div>
    <div class="note">${ic('dot')}Второй независимый paper-портфель для проверки H010 вживую. Исходный портфель B-9 не меняется.</div>`;
}

/* ---------- радар ---------- */
let sortKey = 'rank28', sortAsc = true;
function renderRadar() {
  const g = D.regime, [rico, rcol] = REG[g.tone];
  $('#regime-full').innerHTML = `<div style="display:flex;align-items:center;gap:10px;margin-bottom:6px"><span class="badge t-${g.tone}">${ic(rico)}${esc(g.name)}</span></div>
    <div class="tag" style="margin-bottom:8px">${esc(g.text)}</div>
    <div class="row"><span class="k">${ic('chart')}BTC</span><span class="num">${fmtN(g.btc, 0)} USDT</span></div>
    <div class="row"><span class="k">${ic('trend-up')}От EMA50 / EMA200</span><span class="num"><span class="${tone(g.btc_vs_ema50)}">${fmtP(g.btc_vs_ema50)}</span> / <span class="${tone(g.btc_vs_ema200)}">${fmtP(g.btc_vs_ema200)}</span></span></div>
    <div class="row"><span class="k">${ic('layers')}Ширина рынка</span><span class="num">${fmtN(g.breadth * 100, 0)}% · ${Math.round(g.breadth * D.coins.length)} из ${D.coins.length}</span></div>
    <div class="row"><span class="k">${ic('pulse')}Волатильность BTC, 30д</span><span class="num">${fmtP(g.btc_vol30, 0, false)} · перцентиль ${fmtN(g.btc_vol_pctile * 100, 0)}</span></div>
    <div class="note">${ic('alert')}Режим — описание, а не сигнал. Торгует только правило стратегии B.</div>`;
  lineChart($('#btc'), [{name: 'BTC', data: D.btc.close, color: '--ink', width: 1.6}, {name: 'EMA50', data: D.btc.ema50, color: '--accent'}, {name: 'EMA200', data: D.btc.ema200, color: '--warn', dash: true}]);
  lineChart($('#breadth'), [{name: 'Монет выше EMA50', data: D.breadth, color: '--accent', area: true}], {yfmt: v => fmtN(v, 0) + '%', unit: '%', ymin: 0, ymax: 100});
  const cols = [['coin', 'Монета'], ['spark', '90 дней'], ['close', 'Цена'], ['ret7', '7 дн'], ['ret28', '28 дн'], ['rank28', 'Сила'], ['dist50', 'От EMA50'], ['live_dist', 'Сейчас'], ['to_signal', 'До сигнала'], ['vol30', 'Вол-ть'], ['dd_1y', 'От max года']];
  const rows = D.coins.slice().sort((a, b) => (sortAsc ? 1 : -1) * ((a[sortKey] > b[sortKey]) - (a[sortKey] < b[sortKey])));
  $('#coins').innerHTML = `<div class="scroll"><table><thead><tr>${cols.map(([k, n]) => k == 'spark' ? `<th>${n}</th>` : `<th data-k="${k}" tabindex="0" ${k == sortKey ? `aria-sort="${sortAsc ? 'ascending' : 'descending'}"` : ''}>${n}</th>`).join('')}</tr></thead><tbody>${rows.map(c => `<tr class="clickable" data-coin="${esc(c.coin)}" tabindex="0">
     <td>${coin(c.coin)}</td><td>${spark(c.spark, c.spark_ema, c.in)}</td><td class="num">${fmtPrice(c.close)}</td>
     <td class="num ${tone(c.ret7)}">${fmtP(c.ret7)}</td><td class="num ${tone(c.ret28)}">${fmtP(c.ret28)}</td><td class="num">${c.rank28}</td>
     <td class="num ${tone(c.dist50)}">${fmtP(c.dist50)}</td><td class="num ${tone(c.live_dist)}">${fmtP(c.live_dist)}</td>
     <td class="num">${c.in ? `<span class="badge t-good">${ic('check')}в рынке</span>` : '+' + fmtN(c.to_signal * 100, 1) + '%'}</td>
     <td class="num">${fmtP(c.vol30, 0, false)}</td><td class="num ${tone(c.dd_1y)}">${fmtP(c.dd_1y, 0)}</td></tr>`).join('')}</tbody></table></div>
   <div class="note">${ic('dot')}«До сигнала» — на сколько монета должна вырасти до EMA50 (приближённо: EMA тоже сдвигается). «Сила» — место по доходности за 28 дней.</div>`;
  document.querySelectorAll('#coins th[data-k]').forEach(th => { const go = () => { const k = th.dataset.k; sortAsc = sortKey === k ? !sortAsc : (k == 'rank28' || k == 'coin'); sortKey = k; renderRadar(); };
    th.addEventListener('click', go); th.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } }); });
  const dv = D.deriv, usd = x => x >= 1e9 ? fmtN(x / 1e9, 2) + ' млрд $' : fmtN(x / 1e6, 0) + ' млн $';
  $('#deriv-src').textContent = dv ? `источник: ${dv.source}` : '';
  $('#deriv').innerHTML = dv ? `<div class="scroll"><table><thead><tr><th>Монета</th><th>Funding за 8ч</th><th>Funding, годовых</th><th>Открытый интерес</th><th>OI за 7 дней</th></tr></thead><tbody>${Object.entries(dv.rows).map(([c, x]) => `<tr><td>${coin(c)}</td><td class="num">${fmtP(x.funding_8h, 4)}</td><td class="num">${x.funding_ann > .3 ? `<span class="badge t-warn">${ic('flame')}${fmtP(x.funding_ann, 1)}</span>` : fmtP(x.funding_ann, 1)}</td><td class="num">${usd(x.oi_usd)}</td><td class="num ${tone(x.oi_chg7)}">${x.oi_chg7 == null ? '—' : fmtP(x.oi_chg7)}</td></tr>`).join('')}</tbody></table></div>
    <div class="note">${ic('flame')}${dv.source == 'Hyperliquid' ? 'Bybit недоступен из облака; funding на Hyperliquid начисляется каждый час, показан в пересчёте на 8 часов; истории OI нет. ' : ''}Высокий funding и быстрый рост OI означают перегрев лонгов. По проверкам H001/H002 это фон, а не торговый сигнал.</div>`
    : `<div class="empty">${ic('database')}Данные по деривативам сейчас недоступны.</div>`;
}

/* ---------- исследования ---------- */
function renderResearch() {
  renderH010();
  lineChart($('#ctx'), [{name: 'Стратегия B', data: D.ctx.b, color: '--accent', area: true}, {name: 'Равные веса, всегда в рынке', data: D.ctx.base, color: '--neutral', dash: true}], {pct: true});
  const lab = {pass: ['t-good', 'check', 'прошла'], fail: ['t-bad', 'x', 'закрыта'], open: ['t-warn', 'clock', 'в работе']};
  $('#score').innerHTML = D.hyps.map(h => `<i class="${lab[h.kind][0]}" title="${esc(h.id)}: ${lab[h.kind][2]}">${ic(lab[h.kind][1])}</i>`).join('');
  $('#hyps').innerHTML = D.hyps.map(h => `<div class="hyp"><span class="id">${esc(h.id)}</span><span class="t">${esc(h.title)}</span>
     <span class="badge ${lab[h.kind][0]}">${ic(lab[h.kind][1])}${lab[h.kind][2]}</span><span class="s">${esc(h.status)}</span></div>`).join('');
  const n = D.hyps.length, p = D.hyps.filter(h => h.kind == 'pass').length;
  $('#hyp-sum').textContent = `${n} проверено · ${p} прошла`;
}

/* ---------- H010 ---------- */
function renderH010() {
  const h = D.h010, el = $('#h010');
  if (!h) { el.innerHTML = `<div class="card-h"><span class="ico">${ic('globe')}</span><h2>H010: стратегия B на новых монетах</h2></div><div class="empty">${ic('clock')}Проверка ещё не запускалась.</div>`; return; }
  const b = h.full.strategy_B, e = h.full.equal_weight;
  const col = (title, icon, x) => `<div class="col"><h3>${ic(icon)}${title}</h3>
    <div class="row"><span class="k">Доходность</span><span class="num ${tone(x.total)}">${fmtP(x.total, 0)}</span></div>
    <div class="row"><span class="k">Макс. просадка</span><span class="num c-bad">${fmtP(x.max_dd, 0)}</span></div>
    <div class="row"><span class="k">Calmar</span><span class="num">${fmtN(x.calmar, 2)}</span></div>
    <div class="row"><span class="k">В рынке</span><span class="num">${fmtP(x.avg_exposure, 0, false)}</span></div></div>`;
  const mx = Math.max(...h.by_year.flatMap(y => [Math.abs(y.equal_weight_total), Math.abs(y.strategy_B_total)]), .01);
  const bar = v => { const w = Math.min(50, Math.abs(v) / mx * 50); return `<div class="bar"><span class="track mid" style="position:absolute;left:50%;width:1px;height:100%;background:var(--line-2)"></span><b style="left:${v >= 0 ? 50 : 50 - w}%;width:${w}%;background:${css(v >= 0 ? '--good' : '--bad')}"></b></div>`; };
  const ex = Object.keys(h.excluded || {});
  el.innerHTML = `<div class="card-h"><span class="ico">${ic('globe')}</span><h2>H010: стратегия B на ${h.coins} новых монетах, 2021–2026</h2>
      <span class="right"><span class="badge ${h.pass ? 't-good' : 't-bad'}">${ic(h.pass ? 'check' : 'x')}${h.pass ? 'прошла' : 'не прошла'}</span></span></div>
    <div class="cmp">${col('Стратегия B', 'shield', b)}${col('Равные веса, всегда в рынке', 'layers', e)}</div>
    <div class="legend"><span><i style="background:${css('--muted')}"></i>Доходность по годам: слева — B, справа — равные веса</span></div>
    <div class="bars">${h.by_year.map(y => `<div class="yr"><span class="num c-muted">${y.year}</span>
      <span title="B: ${fmtP(y.strategy_B_total, 0)}">${bar(y.strategy_B_total)}</span><span title="Равные веса: ${fmtP(y.equal_weight_total, 0)}">${bar(y.equal_weight_total)}</span></div>`).join('')}</div>
    <div class="note">${ic('alert')}Фильтр снизил просадку отдельной монеты у ${fmtP(h.share_coins_dd_lower, 0, false)} монет.
      ${ex.length ? `Исключены ${ex.length} монет без непрерывной истории на Binance (${esc(ex.join(', '))}): это часть ошибки выжившего.` : ''}</div>`;
}

/* ---------- карточка монеты ---------- */
const dlg = $('#coin-dlg');
function openCoin(t) {
  const c = D.coins.find(x => x.coin === t), h = D.hist[t]; if (!c || !h) return;
  $('#coin-title').innerHTML = `${avatar(t)}<span>${esc(t)}<div class="tag" style="font:400 12.5px var(--font)">${c.in ? 'в портфеле стратегии B' : 'в кэше: закрытие ниже EMA50'}</div></span>`;
  const st = (l, v, cls = '') => `<div class="stat"><div class="l">${l}</div><div class="v ${cls}">${v}</div></div>`;
  $('#coin-body').innerHTML = `<div class="stat-grid">
      ${st('Цена', fmtPrice(c.close))}${st('От EMA50', fmtP(c.dist50), tone(c.dist50))}${st('7 дней', fmtP(c.ret7), tone(c.ret7))}${st('28 дней', fmtP(c.ret28), tone(c.ret28))}
      ${st('Волатильность 30д', fmtP(c.vol30, 0, false))}${st('От max года', fmtP(c.dd_1y, 0), tone(c.dd_1y))}${st('Сила (из 9)', c.rank28)}${st('До сигнала', c.in ? 'в рынке' : '+' + fmtN(c.to_signal * 100, 1) + '%', c.in ? 'c-good' : '')}</div>
    <div class="chart" id="coin-chart" data-label="Цена ${esc(t)} за год"></div>
    ${D.deriv && D.deriv.rows[t] ? `<div class="row"><span class="k">${ic('flame')}Funding, годовых (${esc(D.deriv.source)})</span><span class="num">${fmtP(D.deriv.rows[t].funding_ann, 1)}</span></div>` : ''}
    <div class="note">${ic('dot')}Монета входит в портфель, когда дневное закрытие выше EMA50; веса меняются раз в 7 дней.</div>`;
  if (typeof dlg.showModal === 'function') dlg.showModal(); else dlg.setAttribute('open', '');
  lineChart($('#coin-chart'), [{name: t, data: h.close, color: '--ink', width: 1.6}, {name: 'EMA50', data: h.ema50, color: '--accent'}, {name: 'EMA200', data: h.ema200, color: '--warn', dash: true}], {yfmt: fmtPrice, height: 260});
}
document.addEventListener('click', e => { const el = e.target.closest('[data-coin]'); if (el) openCoin(el.dataset.coin); });
document.addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('[data-coin]')) { e.preventDefault(); openCoin(e.target.dataset.coin); } });
$('#coin-close').addEventListener('click', () => dlg.close());
dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });

/* ---------- тема ---------- */
const THEMES = [['auto', 'Авто', 'auto'], ['light', 'Светлая', 'sun'], ['dark', 'Тёмная', 'moon']];
function applyTheme(mode) {
  if (mode === 'auto') document.documentElement.removeAttribute('data-theme'); else document.documentElement.setAttribute('data-theme', mode);
  const t = THEMES.find(x => x[0] === mode) || THEMES[0];
  $('#theme-btn').innerHTML = `${ic(t[2])}<span>${t[1]}</span>`;
}
let theme = 'auto'; try { theme = localStorage.getItem('theme') || 'auto'; } catch (e) {}
if (!document.documentElement.hasAttribute('data-theme')) applyTheme(theme); else applyTheme(document.documentElement.getAttribute('data-theme'));
$('#theme-btn').addEventListener('click', () => {
  const cur = document.documentElement.getAttribute('data-theme') || 'auto';
  const next = THEMES[(THEMES.findIndex(x => x[0] === cur) + 1) % THEMES.length][0];
  applyTheme(next); try { localStorage.setItem('theme', next); } catch (e) {}
});

/* ---------- вкладки ---------- */
const TABS = ['overview', 'radar', 'research'];
function route() {
  const t = TABS.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'overview';
  TABS.forEach(x => { $('#' + x).hidden = x !== t; const a = $(`nav a[href="#${x}"]`); if (x === t) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
  ({overview: renderOverview, radar: renderRadar, research: renderResearch})[t]();
}
window.addEventListener('hashchange', route);
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', route);
new MutationObserver(route).observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});
route();
