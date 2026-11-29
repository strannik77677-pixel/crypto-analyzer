"""HTML-отчёт с таблицами и картинками (открывается в браузере, работает на телефоне)."""
import base64, io, json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def _img(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return f'<img src="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}">'


def _pct(x):
    return "" if pd.isna(x) else f"{x*100:.2f}%"


def write_report(path: Path, res, events, robust, verdict, panels, cfg):
    main_h = cfg["main_horizon_h"]
    t = res.copy()
    for c in ["mean", "median", "ci_low", "ci_high", "base_mean", "excess"]:
        t[c] = t[c].map(_pct)
    t["win_rate"] = res["win_rate"].map(lambda x: "" if pd.isna(x) else f"{x*100:.0f}%")
    t["p_value"] = res["p_value"].round(3)
    cols = ["symbol", "split", "horizon_h", "n", "mean", "median", "win_rate", "ci_low", "ci_high",
            "base_mean", "excess", "p_value"]

    # картинка: цена и события по каждой монете
    figs = []
    for s, p in panels.items():
        fig, ax = plt.subplots(figsize=(10, 3))
        ax.plot(p.index, p["close"], lw=0.6, color="#555")
        e = events[(events.symbol == s) & events.get("confirmed", False)]
        if len(e):
            ax.scatter(e["entry_time"], p["close"].reindex(pd.DatetimeIndex(e["entry_time"])), color="#d62728", s=14, zorder=3)
        ax.set_yscale("log"); ax.set_title(f"{s}: входы после капитуляции (красные точки)")
        figs.append(_img(fig))

    ok = "ПРОЙДЕНА" if verdict["pass"] else "НЕ ПРОЙДЕНА"
    color = "#1a7f37" if verdict["pass"] else "#cf222e"
    ev_cols = ["symbol", "trigger_time", "confirmed", "entry_time", "entry_price", "oi_chg", "price_move_atr", "funding_pctile"]
    html = f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>H001 — капитуляция лонгов</title>
<style>body{{font-family:system-ui,sans-serif;max-width:1000px;margin:auto;padding:12px;color:#222}}
table{{border-collapse:collapse;font-size:13px;display:block;overflow-x:auto}}td,th{{border:1px solid #ddd;padding:3px 6px;text-align:right}}
img{{max-width:100%}}.v{{font-size:20px;color:{color};font-weight:bold}}</style>
<h1>H001: отскок после капитуляции лонгов</h1>
<p class="v">Гипотеза {ok}</p>
<p>Правило (записано заранее): {verdict['rule']}.<br>Прошли: {', '.join(verdict['passed_symbols']) or 'никто'}.<br>
Устойчивость (train, пороги ±20%, 27 вариантов × монеты): положительное среднее в
{'' if verdict['robust_share_positive'] is None else f"{verdict['robust_share_positive']*100:.0f}%"} вариантов.</p>
<p>Все доходности после комиссий и проскальзывания ({(cfg['costs']['fee_roundtrip']+cfg['costs']['slippage_roundtrip'])*100:.1f}% за сделку).
base_mean — средняя доходность случайного часа той же выборки, excess — разница. p_value — доля случайных наборов не хуже событий.
Test-выборка {'ОТКРЫТА' if (res.split=='test').any() else 'закрыта (смотрим один раз флагом --final)'}.</p>
<h2>Результаты</h2>{t[cols].to_html(index=False)}
<h2>События</h2>{''.join(figs)}
{events[[c for c in ev_cols if c in events]].round(4).to_html(index=False)}
<h2>Устойчивость порогов (train, {main_h}ч)</h2>{robust.assign(mean=robust['mean'].map(_pct)).to_html(index=False)}
<h2>Ограничения</h2><ul>
<li>Ликвидации оценены через прокси (падение OI вместе с ценой), прямой истории нет.</li>
<li>Событий мало: доверительные интервалы широкие, вывод может быть неустойчивым.</li>
<li>OI с Bybit, funding и цена с Binance: биржи разные, это приближение рынка в целом.</li>
<li>Положительный результат не значит прибыль в будущем: следующий этап — бэктест и paper trading.</li></ul>
"""
    Path(path).write_text(html, encoding="utf-8")
