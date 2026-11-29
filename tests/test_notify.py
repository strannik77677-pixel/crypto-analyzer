import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from notify import messages

D = {"kpi": {"value": 10000, "chg": 0.0, "in": 0, "n": 9, "next_reb": "06.12.2026", "worst_diff": None},
     "coins": [{"coin": "BTC", "in": False, "live_in": True, "live_dist": 0.01}, {"coin": "ETH", "in": False, "live_in": False, "live_dist": -0.1}],
     "regime": {"name": "Медвежий", "text": "", "breadth": 0.0}}


def test_each_event_sent_once():
    m1, s1 = messages(D, {}, "2026-12-01", "success", [], 1)
    assert len(m1) == 1 and "BTC" in m1[0]               # только пересечение EMA50
    m2, _ = messages(D, s1, "2026-12-01", "success", [], 1)
    assert m2 == []                                      # повторный запуск в тот же день молчит


def test_failure_trades_regime_and_weekly():
    st = {"regime": "Бычий"}
    tr = [{"side": "BUY", "symbol": "BTCUSDT", "usdt": 1111.0, "price": 60000.0}]
    m, s = messages(D, st, "2026-12-07", "failure", tr, 0)
    text = "\n".join(m)
    assert "Сбой" in text and "Ребаланс" in text and "Режим рынка сменился" in text and "Неделя" in text
    assert s["regime"] == "Медвежий"
